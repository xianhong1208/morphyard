import { useText } from '../i18n.js'

/** What went wrong, in the page's words; what the server said about it can be opened. */
export default function Problem({ error }) {
  const t = useText()
  return (
    <div role="alert">
      {error && (
        <div className="note bad">
          <p>{error.about && <b>{error.about}: </b>}{t(`errors.${error.code}`) ?? t('errors.unknown')}</p>
          {error.message && <details><summary>{t('server_says')}</summary><p lang="en">{error.message}</p></details>}
        </div>
      )}
    </div>
  )
}
