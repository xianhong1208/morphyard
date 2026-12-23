"""How many log files stay on disk (`logging.max_size`, `logging.backup_count`)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from loguru import logger
from pydantic import ValidationError

from src.config.model import LoggingConfig
from src.log import get_mcptools_logger, get_server_logger, setup_logger


@pytest.fixture(autouse=True)
def _close_log_files():
    yield
    logger.remove()


def _old_files(directory, kind, count):
    """`count` files from earlier days, day 1 the oldest."""
    directory.mkdir(parents=True, exist_ok=True)
    for day in range(1, count + 1):
        path = directory / f"{kind}_2026-01-{day:02}.log"
        path.write_text("old\n")
        os.utime(path, (day * 86400, day * 86400))


def _names(directory):
    return sorted(p.name for p in directory.iterdir())


def test_startup_deletes_all_but_the_newest_backups(tmp_path):
    """TC-LOGF-001: files left by earlier days are cut to backup_count, each kind on its own."""
    _old_files(tmp_path / "server", "info", 6)
    _old_files(tmp_path / "server", "error", 2)
    (tmp_path / "server" / "notes.txt").write_text("mine")
    setup_logger(log_base_dir=str(tmp_path), backup_count=3)
    assert _names(tmp_path / "server") == [
        "error_2026-01-01.log", "error_2026-01-02.log",
        "info_2026-01-04.log", "info_2026-01-05.log", "info_2026-01-06.log", "notes.txt"]


def test_full_files_are_split_and_old_ones_deleted(tmp_path):
    """TC-LOGF-002: while running, a module keeps the current file and backup_count full ones."""
    setup_logger(log_base_dir=str(tmp_path), max_size="1KB", backup_count=2)
    for n in range(60):
        get_mcptools_logger().info(f"line {n} " + "x" * 200)
    files = list((tmp_path / "mcptools").iterdir())
    assert len(files) == 3 and all(f.stat().st_size <= 1024 for f in files)
    assert any("line 59 " in f.read_text() for f in files)


def test_no_empty_files(tmp_path):
    """TC-LOGF-003: a file appears with its first line, so empty ones never push out real errors."""
    setup_logger(log_base_dir=str(tmp_path))
    get_server_logger().info("hello")
    assert [p.name.split("_")[0] for p in (tmp_path / "server").iterdir()] == ["info"]
    assert _names(tmp_path / "api") == []


def test_config_limits():
    """TC-LOGF-004: a negative backup_count is refused; the removed keys still load."""
    with pytest.raises(ValidationError):
        LoggingConfig(backup_count=-1)
    assert LoggingConfig(format="colorized", file="logs/app.log").backup_count == 3


@pytest.mark.parametrize(("max_size", "data_dir", "reason"), [
    ("lots", "data", "lots"),
    ("10MB", "a-file/data", "a-file"),
])
def test_failed_start_says_why(tmp_path, max_size, data_dir, reason):
    """TC-LOGF-005: a start that fails, before or after logging is set up, prints the reason."""
    root = Path(__file__).parent.parent
    shutil.copytree(root / "config", tmp_path / "config")
    config = tmp_path / "config" / "config.yaml"
    config.write_text(config.read_text(encoding="utf-8").replace('"10MB"', f'"{max_size}"'), encoding="utf-8")
    (tmp_path / "a-file").write_text("")
    env = {**os.environ, "AUTH_ENABLED": "false", "SERVER_HOST": "127.0.0.1", "SERVER_PORT": "0",
           "MORPHYARD_DATA_DIR": str(tmp_path / data_dir)}
    run = subprocess.run([sys.executable, str(root / "main.py")], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 1
    failure = [line for line in run.stderr.splitlines() if line.startswith("Startup failed: ")]
    assert failure and reason in failure[0]
