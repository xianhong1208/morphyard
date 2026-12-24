import { useId } from 'react'
import { useText } from '../i18n.js'
import { groupFormats, restricts } from '../tools.js'

function Choice({ name, value, checked, onChange, children }) {
  return (
    <label className="choice">
      <input type="radio" name={name} value={value} checked={checked} onChange={() => onChange(value)} />
      <span>{children}</span>
    </label>
  )
}

function Check({ checked, onChange, children }) {
  return (
    <label className="row check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{children}</span>
    </label>
  )
}

/** A labelled input. `hint` is read out with it. */
function Field({ label, value, onChange, hint, ...input }) {
  const id = useId()
  return (
    <div className="row">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="text" autoComplete="off" value={value} aria-describedby={hint ? `${id}h` : undefined} {...input}
        onChange={(e) => onChange(e.target.value)} />
      {hint && <small id={`${id}h`}>{hint}</small>}
    </div>
  )
}

/** One of a few choices, as buttons in a row: [[value, label], ...] */
function Pick({ label, name, value, onChange, choices }) {
  return (
    <fieldset className="row">
      <legend>{label}</legend>
      <div className="pick">
        {choices.map(([v, text]) => (
          <Choice key={v} name={name} value={v} checked={value === v} onChange={onChange}>{text}</Choice>
        ))}
      </div>
    </fieldset>
  )
}

function Slider({ label, value, onChange, unit = '', ...range }) {
  const id = useId()
  return (
    <div className="row">
      <label htmlFor={id}>{label} <output>{value}{unit}</output></label>
      <input id={id} type="range" value={value} {...range} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )
}

function FileName({ value, onChange }) {
  const t = useText()
  return <Field label={t('options.name')} value={value} placeholder={t('options.name_default')} onChange={onChange} />
}

/** Which pages; `all` when leaving it empty means every page. */
function Pages({ value, onChange, file, all = false, label }) {
  const t = useText()
  const hint = [file?.pages && t('options.page_count', { count: file.pages }), t('options.pages_how')].filter(Boolean).join(' ')
  return <Field label={label ?? t('options.pages')} value={value} onChange={onChange} hint={hint} placeholder={all ? t('options.pages_all') : ''} />
}

function Password({ label, value, onChange, hint }) {
  // "new-password" keeps the browser from filling in the password of this site
  return <Field type="password" autoComplete="new-password" label={label} value={value} onChange={onChange} hint={hint} />
}

function ConvertForm({ values, set, files, conversions }) {
  const t = useText()
  const groups = groupFormats(conversions[files[0]?.format] ?? [])
  return (
    <>
      {groups.length > 0 && (
        <fieldset className="row">
          <legend>{t('tools.convert.target')}</legend>
          {groups.map(([group, formats]) => (
            <div key={group} className="formats">
              <span>{t(`formats.${group}`)}</span>
              <div className="pick">
                {formats.map((f) => (
                  <Choice key={f} name="target" value={f} checked={values.target === f} onChange={(target) => set({ target })}>{f.toUpperCase()}</Choice>
                ))}
              </div>
            </div>
          ))}
        </fieldset>
      )}
      <FileName value={values.name} onChange={(name) => set({ name })} />
      <Check checked={values.keepLayout} onChange={(keepLayout) => set({ keepLayout })}>{t('tools.convert.keep_layout')}</Check>
    </>
  )
}

function NoSettings() {
  const t = useText()
  return <p className="row">{t('options.none')}</p>
}

function ToImagesForm({ values, set, files }) {
  const t = useText()
  return (
    <>
      <Pick label={t('options.image_format')} name="format" value={values.format} onChange={(format) => set({ format })}
        choices={[['png', 'PNG'], ['jpg', 'JPG'], ['webp', 'WEBP']]} />
      <Pick label={t('options.resolution')} name="dpi" value={values.dpi} onChange={(dpi) => set({ dpi })}
        choices={['100', '150', '300'].map((dpi) => [dpi, t(`tools.pdf-to-images.dpi_${dpi}`)])} />
      <Pages all value={values.pages} file={files[0]} onChange={(pages) => set({ pages })} />
    </>
  )
}

function FromImagesForm({ values, set }) {
  const t = useText()
  return (
    <>
      <p className="row">{t('tools.images-to-pdf.order')}</p>
      <Pick label={t('options.paper')} name="size" value={values.size} onChange={(size) => set({ size })}
        choices={[['fit', t('options.paper_fit')], ['a4', 'A4'], ['letter', 'Letter']]} />
      {values.size !== 'fit' && (
        <Pick label={t('options.orientation')} name="orientation" value={values.orientation} onChange={(orientation) => set({ orientation })}
          choices={['auto', 'portrait', 'landscape'].map((o) => [o, t(`options.orientation_${o}`)])} />
      )}
    </>
  )
}

function MergeForm({ values, set }) {
  const t = useText()
  return (
    <>
      <p className="row">{t('tools.merge.order')}</p>
      <FileName value={values.name} onChange={(name) => set({ name })} />
      <Check checked={values.bookmarks} onChange={(bookmarks) => set({ bookmarks })}>{t('tools.merge.bookmarks')}</Check>
    </>
  )
}

function SplitForm({ values, set, files }) {
  const t = useText()
  const each = Number(values.each)
  const parts = files[0]?.pages && Number.isInteger(each) && each > 0 ? Math.ceil(files[0].pages / each) : 0
  return <Field type="number" min="1" step="1" label={t('tools.split.each')} value={values.each} onChange={(each) => set({ each })}
    hint={parts ? t('tools.split.parts', { count: parts, pages: files[0].pages }) : undefined} />
}

function PagesForm({ values, set, files }) {
  return <Pages value={values.pages} file={files[0]} onChange={(pages) => set({ pages })} />
}

function ReorderForm({ values, set, files }) {
  const t = useText()
  const count = files[0]?.pages
  return (
    <>
      <Field label={t('tools.reorder.order')} value={values.order} onChange={(order) => set({ order })}
        hint={[count && t('options.page_count', { count }), t('tools.reorder.how')].filter(Boolean).join(' ')} />
      <p className="row"><button type="button" className="link" onClick={() => set({ order: 'reverse' })}>{t('tools.reorder.reverse')}</button></p>
    </>
  )
}

function RotateForm({ values, set, files }) {
  const t = useText()
  return (
    <>
      <Pick label={t('tools.rotate.degrees')} name="degrees" value={values.degrees} onChange={(degrees) => set({ degrees })}
        choices={['90', '180', '270'].map((d) => [d, t(`tools.rotate.by_${d}`)])} />
      <Pages all value={values.pages} file={files[0]} onChange={(pages) => set({ pages })} />
    </>
  )
}

const LANGUAGES = [['chi_tra+eng', 'traditional'], ['chi_sim+eng', 'simplified'], ['eng', 'english']]

function OcrForm({ values, set }) {
  const t = useText()
  return (
    <>
      <Pick label={t('tools.ocr-pdf.languages')} name="languages" value={values.languages} onChange={(languages) => set({ languages })}
        choices={LANGUAGES.map(([value, key]) => [value, t(`tools.ocr-pdf.${key}`)])} />
      <p className="row">{t('tools.ocr-pdf.skips')}</p>
    </>
  )
}

function CompressForm({ values, set }) {
  const t = useText()
  return (
    <fieldset className="row">
      <legend>{t('tools.compress.level')}</legend>
      <div className="pick levels">
        {['lossless', 'balanced', 'small'].map((level) => (
          <Choice key={level} name="level" value={level} checked={values.level === level} onChange={(value) => set({ level: value })}>
            <b>{t(`tools.compress.${level}`)}</b>
            <small>{t(`tools.compress.${level}_about`)}</small>
          </Choice>
        ))}
      </div>
    </fieldset>
  )
}

function WatermarkImage({ onChange }) {
  const t = useText()
  const id = useId()
  function read(file) {
    if (!file) return onChange(null)
    const reader = new FileReader()
    reader.onload = () => onChange({ name: file.name, size: file.size, base64: reader.result.split(',')[1] ?? '' })
    reader.readAsDataURL(file)
  }
  return (
    <div className="row">
      <label htmlFor={id}>{t('tools.watermark.image')}</label>
      <input id={id} type="file" accept="image/png,image/jpeg" onChange={(e) => read(e.target.files[0])} />
    </div>
  )
}

function WatermarkForm({ values, set, files }) {
  const t = useText()
  const words = values.kind === 'text'
  return (
    <>
      <Pick label={t('tools.watermark.kind')} name="kind" value={values.kind} onChange={(kind) => set({ kind })}
        choices={[['text', t('tools.watermark.text')], ['image', t('tools.watermark.image')]]} />
      {words
        ? <>
            <Field label={t('tools.watermark.text')} value={values.text} placeholder={t('tools.watermark.example')} onChange={(text) => set({ text })} />
            <Slider label={t('tools.watermark.size')} min="6" max="300" value={values.fontSize} onChange={(fontSize) => set({ fontSize })} />
            <Field type="color" label={t('tools.watermark.color')} value={values.color} onChange={(color) => set({ color })} />
          </>
        : <>
            <WatermarkImage onChange={(image) => set({ image })} />
            <Slider label={t('tools.watermark.scale')} unit="%" min="5" max="100" value={values.scale} onChange={(scale) => set({ scale })} />
          </>}
      <Pick label={t('options.position')} name="position" value={values.position} onChange={(position) => set({ position })}
        choices={['diagonal', 'center', 'tiled'].map((p) => [p, t(`tools.watermark.${p}`)])} />
      <Slider label={t('tools.watermark.opacity')} unit="%" min="5" max="100" value={values.opacity} onChange={(opacity) => set({ opacity })} />
      <Pages all value={values.pages} file={files[0]} onChange={(pages) => set({ pages })} />
    </>
  )
}

const PLACES = ['top-left', 'top-center', 'top-right', 'bottom-left', 'bottom-center', 'bottom-right']

function PageNumbersForm({ values, set, files }) {
  const t = useText()
  const formats = ['{page}', '{page} / {total}', t('tools.page-numbers.words')]
  return (
    <>
      <Pick label={t('tools.page-numbers.format')} name="format" value={values.format} onChange={(format) => set({ format })}
        choices={[...formats.map((f) => [f, f.replace('{page}', '1').replace('{total}', '10')]), ['', t('tools.page-numbers.none')]]} />
      {values.format && (
        <>
          <fieldset className="row">
            <legend>{t('options.position')}</legend>
            <div className="pick places">
              {PLACES.map((p) => (
                <Choice key={p} name="position" value={p} checked={values.position === p} onChange={(position) => set({ position })}>{t(`places.${p}`)}</Choice>
              ))}
            </div>
          </fieldset>
          <Field type="number" step="1" label={t('tools.page-numbers.first')} value={values.first} onChange={(first) => set({ first })} />
        </>
      )}
      <Field label={t('tools.page-numbers.header')} value={values.header} onChange={(header) => set({ header })} />
      <Field label={t('tools.page-numbers.footer')} value={values.footer} onChange={(footer) => set({ footer })} />
      <Check checked={values.skipFirst} onChange={(skipFirst) => set({ skipFirst })}>{t('tools.page-numbers.skip_first')}</Check>
      <Pages all value={values.pages} file={files[0]} onChange={(pages) => set({ pages })} />
    </>
  )
}

function ProtectForm({ values, set }) {
  const t = useText()
  return (
    <>
      <Password label={t('options.open_password')} hint={t('tools.protect.open_about')} value={values.password} onChange={(password) => set({ password })} />
      <fieldset className="row">
        <legend>{t('tools.protect.allowed')}</legend>
        {['print', 'copy', 'modify', 'annotate', 'fill'].map((what) => (
          <Check key={what} checked={values[what]} onChange={(on) => set({ [what]: on })}>{t(`tools.protect.${what}`)}</Check>
        ))}
      </fieldset>
      {restricts(values) && (
        <Password label={t('tools.protect.owner')} hint={t('tools.protect.owner_about')} value={values.owner} onChange={(owner) => set({ owner })} />
      )}
      <p className="row">{t('tools.protect.keep')}</p>
    </>
  )
}

function UnlockForm({ values, set }) {
  const t = useText()
  return <Password label={t('tools.unlock.password')} hint={t('tools.unlock.which')} value={values.password} onChange={(password) => set({ password })} />
}

function InfoForm({ values, set }) {
  const t = useText()
  return <Password label={t('options.open_password')} hint={t('tools.info.when')} value={values.password} onChange={(password) => set({ password })} />
}

function CleanForm({ values, set }) {
  const t = useText()
  return (
    <>
      <p className="row">{t('tools.clean.always')}</p>
      <fieldset className="row">
        <legend>{t('tools.clean.also')}</legend>
        {['authors', 'attachments', 'scripts'].map((what) => (
          <Check key={what} checked={values[what]} onChange={(on) => set({ [what]: on })}>{t(`tools.clean.${what}`)}</Check>
        ))}
      </fieldset>
    </>
  )
}

/** The settings of each tool, by slug. */
export const FORMS = {
  convert: ConvertForm,
  'extract-text': NoSettings,
  'ocr-pdf': OcrForm,
  'pdf-to-images': ToImagesForm,
  'images-to-pdf': FromImagesForm,
  merge: MergeForm,
  split: SplitForm,
  'extract-pages': PagesForm,
  'delete-pages': PagesForm,
  reorder: ReorderForm,
  rotate: RotateForm,
  compress: CompressForm,
  watermark: WatermarkForm,
  'page-numbers': PageNumbersForm,
  protect: ProtectForm,
  unlock: UnlockForm,
  info: InfoForm,
  clean: CleanForm,
  inspect: NoSettings,
}
