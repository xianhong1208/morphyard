import { useText } from '../i18n.js'
import Drop from './Drop.jsx'

export function BigDrop({ limits, onFiles }) {
  const t = useText()
  return (
    <Drop big onFiles={onFiles}>
      <b>{t('start.drop')}</b>
      <span>{t('start.limit', { mb: limits.max_file_mb })}</span>
      <span>{t('start.kept', { minutes: Math.round(limits.keep_sec / 60) })}</span>
    </Drop>
  )
}

export default function Start({ limits, onFiles }) {
  const t = useText()
  return (
    <div className="start">
      <h1>{t('start.title')}</h1>
      <BigDrop limits={limits} onFiles={onFiles} />
    </div>
  )
}
