import { useText } from '../i18n.js'
import { groupFormats } from '../tools.js'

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

function FileName({ value, onChange }) {
  const t = useText()
  return (
    <div className="row">
      <label htmlFor="name">{t('options.name')}</label>
      <input id="name" type="text" value={value} placeholder={t('options.name_default')} autoComplete="off"
        onChange={(e) => onChange(e.target.value)} />
    </div>
  )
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

/** The settings of each tool, by slug. */
export const FORMS = { convert: ConvertForm, merge: MergeForm, compress: CompressForm }
