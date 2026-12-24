import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import * as api from './api.js'
import Files from './components/Files.jsx'
import Map from './components/Map.jsx'
import Problem from './components/Problem.jsx'
import SignIn from './components/SignIn.jsx'
import Start from './components/Start.jsx'
import Station from './components/Station.jsx'
import Trip from './components/Trip.jsx'
import { Language, readLanguage, storeLanguage, translate } from './i18n.js'
import { follow, go, usePath } from './router.js'
import { toolBySlug } from './tools.js'
import { EMPTY, chosen, tripReducer } from './trip.js'

/** The error a failed sign-in brings back in the address; read once, then taken out of it. */
function takeSignInError() {
  const query = new URLSearchParams(location.search)
  const code = query.get('sign_in_error')
  if (!code) return null
  query.delete('sign_in_error')
  history.replaceState(null, '', location.pathname + (query.size ? `?${query}` : ''))
  return new api.ApiError(code)
}

const signInError = takeSignInError()

export default function App() {
  const [language, setLanguage] = useState(readLanguage)
  const [session, setSession] = useState(null)
  const [catalog, setCatalog] = useState(null)
  const [trip, dispatch] = useReducer(tripReducer, EMPTY)
  const [uploads, setUploads] = useState([])       // {id, name, done}
  const [run, setRun] = useState(null)             // {tool, job}
  const [answer, setAnswer] = useState(null)       // {of, report, notices}: from a tool that made no file
  const [problem, setProblem] = useState(signInError)
  const [dragging, setDragging] = useState(false)
  const stop = useRef(null)
  const path = usePath()
  const t = (key, values) => translate(language, key, values)

  const slug = path.match(/^\/tools\/([^/]+)\/?$/)?.[1]
  const tool = slug && toolBySlug(slug)
  const files = chosen(trip)
  const question = `${slug} ${files.map((f) => f.file_id)}`
  const signedOut = session?.sign_in_required && !session.user

  /** Show an error; one that says the session is over leads to the sign-in page. */
  const fail = useCallback((error) => {
    if (error.name === 'AbortError') return
    if (error.code === 'sign_in_required') setSession((s) => s && { ...s, user: null })
    setProblem(error)
  }, [])

  const open = useCallback(async () => {
    try {
      const now = await api.getSession()
      setSession(now)
      if (!now.sign_in_required || now.user) setCatalog(await api.getTools())
    } catch (error) {
      fail(error)
    }
  }, [fail])
  // eslint-disable-next-line react-hooks/set-state-in-effect -- open() sets state after its request
  useEffect(() => { open() }, [open])

  useEffect(() => {
    document.documentElement.lang = language === 'zh-TW' ? 'zh-Hant-TW' : language
    const page = tool ? translate(language, `tools.${tool.slug}.name`) : translate(language, 'tagline')
    document.title = `${page} | Morphyard`
  }, [language, tool])

  const addFiles = useCallback(async (list) => {
    setProblem(null)
    const files = [...list]
    const waiting = files.map((file) => ({ id: crypto.getRandomValues(new Uint32Array(1))[0], file }))
    setUploads((all) => [...all, ...waiting.map(({ id, file }) => ({ id, name: file.name, done: 0 }))])
    for (const { id, file } of waiting) {
      try {
        if (file.size > catalog.limits.max_file_mb * 1024 * 1024) throw new api.ApiError('too_large')
        const stored = await api.uploadFile(file, (done) =>
          setUploads((all) => all.map((u) => (u.id === id ? { ...u, done } : u))))
        dispatch({ type: 'add', file: stored })
      } catch (error) {
        fail(Object.assign(error, { about: file.name }))
      }
      setUploads((all) => all.filter((u) => u.id !== id))
    }
  }, [catalog, fail])

  // A file may be dropped anywhere on the page.
  useEffect(() => {
    if (!catalog || run) return undefined
    const holdsFiles = (e) => e.dataTransfer?.types.includes('Files')
    const over = (e) => { if (holdsFiles(e)) { e.preventDefault(); setDragging(true) } }
    const leave = (e) => { if (!e.relatedTarget) setDragging(false) }
    const drop = (e) => {
      if (!holdsFiles(e)) return
      e.preventDefault()
      setDragging(false)
      addFiles(e.dataTransfer.files)
    }
    addEventListener('dragover', over)
    addEventListener('dragleave', leave)
    addEventListener('drop', drop)
    return () => {
      removeEventListener('dragover', over)
      removeEventListener('dragleave', leave)
      removeEventListener('drop', drop)
    }
  }, [catalog, run, addFiles])

  async function start(toRun, options) {
    stop.current = new AbortController()
    setProblem(null)
    setAnswer(null)
    setRun({ tool: toRun, job: null })
    try {
      const job = await api.runTool(toRun.name, options, files, (now) => setRun({ tool: toRun, job: now }),
                                    stop.current.signal)
      if (job.status === 'completed' && !job.result.files.length) {
        setAnswer({ of: question, report: job.result.report, notices: job.result.notices })
      } else if (job.status === 'completed') {
        dispatch({ type: 'arrive', tool: toRun.name, files: job.result.files,
                   notices: job.result.notices, from: files })
        go('/')
      }
    } catch (error) {
      fail(error)
    }
    setRun(null)
  }

  function clear() {
    setProblem(null)
    dispatch({ type: 'clear' })
    go('/')
  }

  async function signOut() {
    try {
      const now = await api.signOut()
      setCatalog(null)
      clear()
      setSession(now)
    } catch (error) {
      fail(error)
    }
  }

  function signedIn(now) {
    setProblem(null)
    setSession(now)
    open()
  }

  function switchLanguage() {
    const next = language === 'en' ? 'zh-TW' : 'en'
    storeLanguage(next)
    setLanguage(next)
  }

  function page() {
    if (signedOut) return <SignIn ways={session.ways} onSignedIn={signedIn} onError={fail} next={path} />
    if (!catalog) {
      return problem ? <button className="run" onClick={() => { setProblem(null); open() }}>{t('try_again')}</button>
        : <p>{t('loading')}</p>
    }
    if (path !== '/' && !tool) return <h1>{t('missing.title')}</h1>
    const offers = Object.fromEntries(catalog.tools.map((offer) => [offer.name, offer]))
    if (tool && !offers[tool.name]) {
      return <><h1>{t('missing.tool_title')}</h1><p>{t('missing.tool_about')}</p></>
    }
    const busy = Boolean(run || uploads.length)
    const started = trip.files.length > 0 || trip.stops.length > 0 || uploads.length > 0
    return (
      <>
        {started
          ? <>
              <Files trip={trip} uploads={uploads} dispatch={dispatch} onFiles={addFiles} onClear={clear} locked={Boolean(run)} />
              <Trip trip={trip} next={run?.tool ?? tool} locked={Boolean(run)} onVisit={(stop) => { setProblem(null); dispatch({ type: 'visit', stop }) }} />
            </>
          : !tool && <Start limits={catalog.limits} onFiles={addFiles} />}
        {tool
          ? <Station key={offers[tool.name].max_files > 1 ? tool.slug : `${tool.slug} ${files[0]?.file_id}`} tool={tool} offer={offers[tool.name]}
              files={files} conversions={catalog.conversions} limits={catalog.limits} run={run} busy={busy}
              answer={answer?.of === question ? answer : null}
              started={started} onFiles={addFiles} onRun={(options) => start(tool, options)} onCancel={() => stop.current.abort()} />
          : <Map offers={offers} files={files} conversions={catalog.conversions} />}
      </>
    )
  }

  return (
    <Language value={language}>
      <div className={dragging ? 'app dragging' : 'app'}>
        <header>
          <a href="/" className="logo" onClick={follow}>Morphyard</a>
          <nav>
            {catalog && path !== '/' && <a href="/" onClick={follow}>{t('all_tools')}</a>}
            <button className="link" lang={language === 'en' ? 'zh-Hant-TW' : 'en'} onClick={switchLanguage}>{t('other_language')}</button>
            {session?.user && <><span className="who">{session.user.name}</span><button className="link" onClick={signOut}>{t('sign_out')}</button></>}
          </nav>
        </header>
        <main>
          <Problem error={problem} />
          {page()}
        </main>
        <footer>
          <a href="/about">{t('about')}</a>
          <a href="/licences.txt">{t('licences')}</a>
        </footer>
      </div>
    </Language>
  )
}
