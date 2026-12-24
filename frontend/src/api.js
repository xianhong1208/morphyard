/** A refusal or failure. `code` picks the text shown (`errors.<code>`); `message` is the server's. */
export class ApiError extends Error {
  constructor(code, message = '', details = {}) {
    super(message)
    this.code = code
    this.details = details
  }
}

const HEADERS = { 'X-Morphyard-Web': '1' }

function refusal(status, body) {
  return new ApiError(body?.error?.toLowerCase?.() ?? 'unexpected_answer', body?.message ?? `HTTP ${status}`,
                      body?.details)
}

async function call(method, path, body, signal) {
  let answer
  try {
    answer = await fetch(`/api/web${path}`, {
      method, signal,
      headers: body ? { ...HEADERS, 'Content-Type': 'application/json' } : HEADERS,
      body: body && JSON.stringify(body),
    })
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new ApiError('offline')
  }
  const json = await answer.json().catch(() => null)
  if (!answer.ok || !json) throw refusal(answer.status, json)
  return json
}

export const getSession = () => call('GET', '/session')
export const signInWithToken = (token) => call('POST', '/session', { token })
export const signOut = () => call('DELETE', '/session')
export const getTools = () => call('GET', '/tools')
export const signInAddress = (path) => `/api/web/sign-in?next=${encodeURIComponent(path)}`

/** Upload one file. XMLHttpRequest, because fetch cannot say how much has been sent. */
export function uploadFile(file, onProgress) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', '/api/web/files')
    request.responseType = 'json'
    for (const [name, value] of Object.entries(HEADERS)) request.setRequestHeader(name, value)
    request.setRequestHeader('X-File-Name', encodeURIComponent(file.name))
    request.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total)
    request.onerror = () => reject(new ApiError('offline'))
    request.onload = () => (request.status === 201 && request.response
      ? resolve(request.response) : reject(refusal(request.status, request.response)))
    request.send(file)
  })
}

/**
 * Run a tool and wait for it. `onJob` gets the job each time the server answers. Aborting stops the
 * job on the server too, also when it comes before the server has said which job it is.
 */
export async function runTool(tool, options, files, onJob, signal) {
  let job = await call('POST', '/jobs', { tool, options, files: files.map((f) => f.file_id) })
  onJob(job)
  try {
    while (job.status === 'queued' || job.status === 'running') {
      // The first answers come fast, so a queue shows; then each request waits for the job.
      job = await call('GET', `/jobs/${job.job_id}?wait=${job.seconds < 2 ? 1 : 15}`, undefined, signal)
      onJob(job)
    }
  } catch (error) {
    if (error.name === 'AbortError') await call('DELETE', `/jobs/${job.job_id}`)
    throw error
  }
  if (job.status === 'failed') throw new ApiError(job.error.code, job.error.message)
  return job
}
