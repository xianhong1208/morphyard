import { useEffect, useRef } from 'react'
import { saved, size } from '../format.js'
import { useText } from '../i18n.js'
import { toolByName } from '../tools.js'

const total = (files) => files.reduce((sum, f) => sum + f.size, 0)

/**
 * The files' way so far: one station per step, and the one they are about to reach. An earlier
 * station can be gone back to; with a tool open, only the stations it would continue from show.
 */
export default function Trip({ trip, next, locked, onVisit }) {
  const t = useText()
  const { at } = trip
  const stops = next ? trip.stops.slice(0, at + 1) : trip.stops
  const list = useRef(null)
  // On a narrow screen the list scrolls: keep the latest station in view.
  useEffect(() => { list.current?.scrollTo({ left: list.current.scrollWidth }) }, [stops.length, next])
  if (!stops.length) return null
  const here = stops[at]
  return (
    <>
      <ol className="trip" ref={list} aria-label={t('trip.label')}>
        {stops.map((stop, i) => {
          const tool = stop.tool && toolByName(stop.tool)
          const formats = [...new Set(stop.files.map((f) => f.format?.toUpperCase() ?? t('files.unknown_format')))]
          const percent = tool?.slug === 'compress' ? saved(total(stop.from), total(stop.files)) : 0
          return (
            <li key={i} data-line={tool ? tool.line : 'origin'} className={i === at ? 'here' : ''}
              aria-current={i === at ? 'step' : undefined}>
              <button disabled={locked || i === at} onClick={() => onVisit(i)}>
                <i />
                <b>{tool ? t(`tools.${tool.slug}.name`) : t('trip.origin', { count: stop.files.length })}</b>
                <span>{formats.join(', ')}, {size(total(stop.files))}</span>
                {stop.files.length > 1 && <span>{t('files.title', { count: stop.files.length })}</span>}
                {percent > 0 && <span>{t('trip.smaller', { percent })}</span>}
              </button>
            </li>
          )
        })}
        {next && (
          <li className="next" data-line={next.line}>
            <i />
            <b>{t(`tools.${next.slug}.name`)}</b>
            <span>{t('trip.next')}</span>
          </li>
        )}
      </ol>
      <div role="status">
        {!next && here.notices?.map((code) => t(`notices.${code}`) && <p key={code} className="note">{t(`notices.${code}`)}</p>)}
      </div>
    </>
  )
}
