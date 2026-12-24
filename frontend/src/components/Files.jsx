import { size } from '../format.js'
import { useText } from '../i18n.js'
import { chosen } from '../trip.js'
import Drop from './Drop.jsx'

/** Start every download. The browser may ask once whether this site may save several files. */
function downloadAll(files) {
  files.forEach((file, i) => setTimeout(() => {
    const link = document.createElement('a')
    link.href = file.download
    link.download = file.name
    link.click()
  }, i * 300))
}

/** The files on the table: which ones the next tool gets, their order, and the downloads of results. */
export default function Files({ trip, uploads, dispatch, onFiles, onClear, locked }) {
  const t = useText()
  const { files, stops, at } = trip
  const one = files.length === 1 && !uploads.length
  const results = at > 0 ? files.filter((f) => stops[at].files.some((r) => r.file_id === f.file_id)) : []
  const picked = chosen(trip)
  const facts = (f) => [f.format?.toUpperCase() ?? t('files.unknown_format'), f.pages && t('files.pages', { count: f.pages }), size(f.size)]
    .filter(Boolean).join(', ')
  return (
    <section className="files">
      <div className="top">
        <h1>{one ? files[0].name : t('files.title', { count: files.length + uploads.length })}</h1>
        <div className="actions">
          {results.length === 1 && <a className="run" href={results[0].download} download={results[0].name}>{t('files.download', { name: results[0].name })}</a>}
          {results.length > 1 && <button className="run" onClick={() => downloadAll(results)}>{t('files.download_all', { count: results.length })}</button>}
          <Drop onFiles={onFiles} disabled={locked}>{t('files.add')}</Drop>
          <button className="link" onClick={onClear} disabled={locked}>{t('files.clear')}</button>
        </div>
      </div>
      {!one && (
        <>
          {files.length > 1 && (
            <label className="all">
              <input type="checkbox" checked={picked.length === files.length} disabled={locked}
                ref={(box) => { if (box) box.indeterminate = picked.length > 0 && picked.length < files.length }}
                onChange={(e) => dispatch({ type: 'choose', on: e.target.checked })} />
              <span>{t('files.chosen', { count: picked.length })}</span>
            </label>
          )}
          <ol>
            {files.map((f, i) => (
              <li key={f.file_id} className={f.off ? 'off' : ''}>
                <label className="name">
                  <input type="checkbox" checked={!f.off} disabled={locked} onChange={(e) => dispatch({ type: 'choose', id: f.file_id, on: e.target.checked })} />
                  <span>{f.name}</span>
                </label>
                <span className="meta">{facts(f)}</span>
                {results.length > 1 && results.includes(f) && <a href={f.download} download={f.name} aria-label={t('files.download', { name: f.name })}>{t('files.download_one')}</a>}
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
          {picked.length > 1 && <p className="hint">{t('files.one_only')}</p>}
        </>
      )}
    </section>
  )
}
