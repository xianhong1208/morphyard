import { useState } from 'react'
import { signInAddress, signInWithToken } from '../api.js'
import { useText } from '../i18n.js'

export default function SignIn({ ways, next, onSignedIn, onError }) {
  const t = useText()
  const [token, setToken] = useState('')
  const [busy, setBusy] = useState(false)
  const redirect = ways.includes('mcp_gate')

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    try {
      onSignedIn(await signInWithToken(token))
    } catch (error) {
      onError(error)
      setBusy(false)
    }
  }

  return (
    <section className="station" data-line="origin">
      <div className="sign">
        <h1>{t('sign_in.title')}</h1>
        <p>{t('sign_in.about')}</p>
      </div>
      <div>
        {redirect && <p className="row"><a className="run" href={signInAddress(next)}>{t('sign_in.mcp_gate')}</a></p>}
        <form onSubmit={submit}>
          <h2>{redirect ? t('sign_in.or') : t('sign_in.token')}</h2>
          {!redirect && <p className="row">{t('sign_in.only_token')}</p>}
          <div className="row">
            <label htmlFor="token" className={redirect ? undefined : 'hidden'}>{t('sign_in.token')}</label>
            <input id="token" type="password" autoComplete="off" spellCheck="false" value={token} onChange={(e) => setToken(e.target.value)} />
          </div>
          <button className={redirect ? 'run quiet' : 'run'} disabled={busy || !token.trim()}>{t('sign_in.submit')}</button>
        </form>
      </div>
    </section>
  )
}
