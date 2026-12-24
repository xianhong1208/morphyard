import { useRef } from 'react'
import { stem } from '../format.js'
import { useText } from '../i18n.js'

/** "D:20261224125917+08'00'" -> "2026-12-24 12:59"; anything else as it is. */
export const readDate = (value) => value.replace(/^D:(\d{4})(\d\d)(\d\d)(\d\d)(\d\d).*$/, '$1-$2-$3 $4:$5')

function Rows({ rows }) {
  return (
    <dl className="rows">
      {rows.filter(([, value]) => value !== undefined && value !== '').map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  )
}

function TextAnswer({ report, file }) {
  const t = useText()
  const box = useRef(null)
  if (!report.trim()) return <p className="note">{t('answer.no_text')}</p>
  function copy() {
    box.current.select()
    document.execCommand('copy')  // navigator.clipboard is missing on plain http, as on a LAN
  }
  function save() {
    const link = document.createElement('a')
    link.href = URL.createObjectURL(new Blob([report], { type: 'text/markdown' }))
    link.download = `${stem(file.name)}.md`
    link.click()
    URL.revokeObjectURL(link.href)
  }
  return (
    <>
      <div className="go">
        <button type="button" className="run" onClick={save}>{t('files.download', { name: `${stem(file.name)}.md` })}</button>
        <button type="button" className="link" onClick={copy}>{t('answer.copy')}</button>
      </div>
      <textarea ref={box} readOnly rows={Math.min(18, report.split('\n').length + 1)} value={report} aria-label={t('answer.title')} />
    </>
  )
}

function InspectAnswer({ report, file, conversions }) {
  const t = useText()
  return <Rows rows={[
    [t('answer.format'), report.detected_format?.toUpperCase() ?? t('files.unknown_format')],
    [t('answer.pages'), report.page_count],
    [t('answer.converts_to'), (conversions[file.format] ?? []).map((f) => f.toUpperCase()).join(', ') || t('answer.nothing')],
  ]} />
}

function InfoAnswer({ report }) {
  const t = useText()
  const { info = {}, encryption, javascript, annotations } = report
  if (encryption?.needs_open_password && !report.page_count) return <p className="note">{t('answer.locked')}</p>
  const yes = (value) => t(value ? 'answer.yes' : 'answer.no')
  const scripts = javascript.document_scripts.length || javascript.open_action_is_javascript || javascript.document_actions
    || javascript.pages_with_actions || javascript.annotations_with_actions
  const refused = Object.entries(encryption?.permissions ?? {}).filter(([, allowed]) => !allowed).length
  return <Rows rows={[
    [t('answer.document_title'), info.Title],
    ...['Author', 'Subject', 'Keywords', 'Creator', 'Producer'].map((key) => [t(`answer.${key.toLowerCase()}`), info[key]]),
    ...['CreationDate', 'ModDate'].map((key) => [t(`answer.${key.toLowerCase()}`), info[key] && readDate(info[key])]),
    [t('answer.pages'), report.page_count],
    [t('answer.version'), report.pdf_version],
    [t('answer.encrypted'), report.encrypted ? encryption.method : t('answer.no')],
    [t('answer.restricted'), report.encrypted ? yes(refused) : undefined],
    [t('answer.commenters'), annotations.authors.join(', ') || t('answer.nothing')],
    [t('answer.attachments'), report.embedded_files.join(', ') || (report.file_attachment_annotations ? t('answer.yes') : t('answer.nothing'))],
    [t('answer.scripts'), yes(scripts)],
  ]} />
}

const ANSWERS = { 'extract-text': TextAnswer, inspect: InspectAnswer, info: InfoAnswer }

/** What a tool found out, for the tools that make no file; else why there is none. */
export default function Answer({ slug, answer, file, conversions }) {
  const t = useText()
  const Shown = ANSWERS[slug]
  return (
    <section className="answer" role="status">
      <h2>{t('answer.title')}</h2>
      {answer.notices.map((code) => <p key={code} className="note">{t(`notices.${code}`)}</p>)}
      {Shown && <Shown report={answer.report} file={file} conversions={conversions} />}
    </section>
  )
}
