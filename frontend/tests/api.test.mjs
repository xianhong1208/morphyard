import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { runTool, signInAddress, signInWithToken } from '../src/api.js'

const realFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = realFetch })

/** A server that gives `answers` in turn ([status, body]) and keeps what it was asked. */
function server(...answers) {
  const asked = []
  globalThis.fetch = async (url, { method, signal, headers, body }) => {
    signal?.throwIfAborted()
    asked.push({ call: `${method} ${url.replace(/\?.*/, '')}`, headers, body: body && JSON.parse(body) })
    const [status, answer] = answers.shift()
    if (typeof answer === 'function') return answer()
    return new Response(JSON.stringify(answer), { status })
  }
  return asked
}
const job = (status, more) => ({ job_id: 'j1', status, seconds: 0, ...more })
const files = [{ file_id: 'a' }, { file_id: 'b' }]

test('TC-WUI-030 a run is started with the files in order and followed until it is done', async () => {
  const asked = server([202, job('queued')], [200, job('running')], [200, job('completed', { result: 1 })])
  const seen = []
  const done = await runTool('pdf_merge', { bookmarks: true }, files, (j) => seen.push(j.status))
  assert.equal(done.result, 1)
  assert.deepEqual(seen, ['queued', 'running', 'completed'])
  assert.deepEqual(asked[0].body, { tool: 'pdf_merge', options: { bookmarks: true }, files: ['a', 'b'] })
  assert.equal(asked[0].headers['X-Morphyard-Web'], '1')
})

test('TC-WUI-031 cancelling stops the job on the server, even before its id is known', async () => {
  const stop = new AbortController()
  const asked = server([202, () => { stop.abort(); return new Response(JSON.stringify(job('running'))) }],
                       [200, job('cancelled')])
  await assert.rejects(runTool('pdf_merge', {}, files, () => {}, stop.signal), { name: 'AbortError' })
  assert.deepEqual(asked.map((a) => a.call), ['POST /api/web/jobs', 'DELETE /api/web/jobs/j1'])
})

test('TC-WUI-032 refusals and failed runs carry the server\'s code; other answers and no answer have their own', async () => {
  server([429, { error: 'quota_exceeded', message: 'm' }])
  await assert.rejects(runTool('x', {}, files, () => {}), { code: 'quota_exceeded', message: 'm' })
  server([202, job('failed', { error: { code: 'conversion_failed', message: 'why' } })])
  await assert.rejects(runTool('x', {}, files, () => {}), { code: 'conversion_failed', message: 'why' })
  server([502, () => new Response('<html>', { status: 502 })])
  await assert.rejects(signInWithToken('t'), { code: 'unexpected_answer' })
  server([0, () => { throw new TypeError('failed to fetch') }])
  await assert.rejects(signInWithToken('t'), { code: 'offline' })
})

test('TC-WUI-033 the sign-in address brings the person back to the page they were on', () => {
  assert.equal(signInAddress('/tools/merge'), '/api/web/sign-in?next=%2Ftools%2Fmerge')
})
