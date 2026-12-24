import { useText } from '../i18n.js'
import { follow } from '../router.js'
import { LINES, TOOLS, fits } from '../tools.js'

/** The tools as stations on four lines; with files chosen, only the stations those files can go to. */
export default function Map({ offers, files, conversions }) {
  const t = useText()
  const mine = TOOLS.filter((tool) => offers[tool.name])
  const open = mine.filter((tool) => !files.length || fits(tool, offers[tool.name], files, conversions))
  if (!open.length) {
    return <p className="note">{mine.length ? t('map.none', { count: files.length }) : t('map.not_allowed')}</p>
  }
  return (
    <nav className="map" aria-label={t('map.label')}>
      {LINES.map((line) => [line, open.filter((tool) => tool.line === line)]).filter(([, tools]) => tools.length).map(([line, tools]) => (
        <section key={line} data-line={line}>
          <h2>{t(`lines.${line}`)}</h2>
          <div className="line">
            {tools.map((tool) => (
              <a key={tool.slug} href={`/tools/${tool.slug}`} onClick={follow}>
                <i />
                <b>{t(`tools.${tool.slug}.name`)}</b>
                <span>{t(`tools.${tool.slug}.about`)}</span>
              </a>
            ))}
          </div>
        </section>
      ))}
    </nav>
  )
}
