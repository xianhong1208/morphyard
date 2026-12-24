import { useRef, useState } from 'react'
import { useText } from '../i18n.js'
import { follow } from '../router.js'
import { obstacle } from '../tools.js'
import Answer from './Answer.jsx'
import { BigDrop } from './Start.jsx'
import { FORMS } from './forms.jsx'

function Progress({ job }) {
  const t = useText()
  let text = t('run.sending')
  if (job?.status === 'queued') text = t('run.queued', { place: job.queue_position ?? 1 })
  else if (job) text = t('run.running', { seconds: Math.round(job.seconds) })
  return <><p role="status">{text}</p><progress aria-label={text} /></>
}

function whyNot(t, why) {
  if (!why) return null
  if (why.why !== 'wrong_format') return t(`obstacles.${why.why}`, { count: why.count })
  return t(why.pdf ? 'obstacles.wrong_format_pdf' : 'obstacles.wrong_format', { name: why.file.name })
}

/** One tool: what it does, its settings, and running it. */
export default function Station({ tool, offer, files, conversions, limits, run, busy, started, answer, onFiles, onRun, onCancel }) {
  const t = useText()
  const [values, setValues] = useState(() => tool.start(files, conversions))
  const [problem, setProblem] = useState(null)
  const settings = useRef(null)
  const Form = FORMS[tool.slug]
  const why = obstacle(tool, offer, files, conversions)
  if (why) why.pdf = offer.input_formats?.join() === 'pdf' && Boolean(conversions[why.file?.format]?.includes('pdf'))
  const running = run?.tool === tool
  let hint = started ? whyNot(t, why) : null  // before the first file, the drop zone says it
  if (offer.needs_scope) hint = t('obstacles.needs_scope', { scope: offer.needs_scope })

  function submit(event) {
    event.preventDefault()
    const wrong = tool.problem?.(values, files, limits) ?? null
    setProblem(wrong)
    if (wrong) settings.current.querySelector('input[type=text], input[type=password], input[type=number], input')?.focus()
    else onRun(tool.options(values, files))
  }

  return (
    <section className="station" data-line={tool.line}>
      <div className="sign">
        <h2>{t(`tools.${tool.slug}.name`)}</h2>
        <p>{t(`tools.${tool.slug}.about`)}</p>
      </div>
      <form onSubmit={submit} noValidate>
        {started
          ? <fieldset disabled={busy} ref={settings}>
              <Form values={values} files={files} conversions={conversions}
                set={(change) => { setProblem(null); setValues((now) => ({ ...now, ...change })) }} />
            </fieldset>
          : <BigDrop limits={limits} onFiles={onFiles} />}
        {hint && !busy && <p className="note" id="why-not">{hint}</p>}
        <div role="alert">{problem && <p className="note bad">{t(`problems.${problem.key}`, problem)}</p>}</div>
        <div className="go">
          {started && !running && <button className="run" disabled={busy || Boolean(hint)} aria-describedby={hint && !busy ? 'why-not' : undefined}>{t(`tools.${tool.slug}.name`)}</button>}
          {running
            ? <button type="button" className="link" onClick={onCancel}>{t('run.cancel')}</button>
            : <a href="/" onClick={follow}>{t('run.back')}</a>}
        </div>
        {running && <Progress job={run.job} />}
        {answer && !running && <Answer slug={tool.slug} answer={answer} file={files[0]} conversions={conversions} />}
      </form>
    </section>
  )
}
