import { size } from '../format.js'
import { useText } from '../i18n.js'
import Drop from './Drop.jsx'

/** The files the next tool gets, and the downloads when they are results. */
export default function Files({ trip, uploads, dispatch, onFiles, onClear, locked }) {
  const t = useText()
  const { files, stops } = trip
  const one = files.length === 1 && !uploads.length
  const results = stops.length > 1 ? stops.at(-1).files : []
  const isResult = (file) => results.some((r) => r.file_id === file.file_id)
  return (
    <section className="files">
      <div className="top">
        <h1>{one ? files[0].name : t('files.title', { count: files.length + uploads.length })}</h1>
        <div className="actions">
          {files.filter(isResult).map((f) => (
            <a key={f.file_id} className="run" href={f.download} download={f.name}>{t('files.download', { name: f.name })}</a>
          ))}
          <Drop onFiles={onFiles} disabled={locked}>{t('files.add')}</Drop>
          <button className="link" onClick={onClear} disabled={locked}>{t('files.clear')}</button>
        </div>
      </div>
      {!one && (
        <ol>
          {files.map((f, i) => (
            <li key={f.file_id}>
              <span className="name">{f.name}</span>
              <span className="meta">{f.format?.toUpperCase() ?? t('files.unknown_format')}, {size(f.size)}</span>
              <span className="moves">
                <button onClick={() => dispatch({ type: 'move', id: f.file_id, by: -1 })} disabled={locked || i === 0}
                  aria-label={t('files.up', { name: f.name })}>↑</button>
                <button onClick={() => dispatch({ type: 'move', id: f.file_id, by: 1 })} disabled={locked || i === files.length - 1}
                  aria-label={t('files.down', { name: f.name })}>↓</button>
                <button onClick={() => dispatch({ type: 'remove', id: f.file_id })} disabled={locked}
                  aria-label={t('files.remove', { name: f.name })}>×</button>
              </span>
            </li>
          ))}
          {uploads.map((u) => (
            <li key={u.id}>
              <span className="name">{t('files.uploading', { name: u.name })}</span>
              <progress value={u.done} aria-label={t('files.uploading', { name: u.name })} />
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}
