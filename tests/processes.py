"""Is a process still running? For tests that check that an engine was killed."""


def alive(pid: int) -> bool:
    """False once the process has ended, reaped or not: state Z (not reaped yet) or X (being reaped, which
    /proc can show for a moment after Z)."""
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(") ", 1)[1][0] not in "ZX"
    except OSError:  # gone, possibly while being read
        return False
