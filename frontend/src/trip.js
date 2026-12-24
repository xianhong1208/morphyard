/**
 * What the person is working on.
 *
 *   files  the files the next tool gets
 *   stops  how they came to be: first the files as uploaded ({tool: null}), then one stop per run
 */
export const EMPTY = { files: [], stops: [] }

/** Until the first run, the first stop is simply the uploaded files. */
function withFiles(trip, files) {
  if (trip.stops.length > 1) return { ...trip, files }
  return files.length ? { files, stops: [{ tool: null, files }] } : EMPTY
}

export function tripReducer(trip, action) {
  switch (action.type) {
    case 'add':
      return withFiles(trip, [...trip.files, action.file])
    case 'remove':
      return withFiles(trip, trip.files.filter((f) => f.file_id !== action.id))
    case 'move': {
      const from = trip.files.findIndex((f) => f.file_id === action.id)
      const to = from + action.by
      if (to < 0) return trip
      const files = [...trip.files]
      files.splice(to, 0, ...files.splice(from, 1))
      return withFiles(trip, files)
    }
    case 'arrive':
      return {
        files: action.files,
        stops: [...trip.stops, { tool: action.tool, files: action.files, notices: action.notices,
                                 from: action.from }],
      }
    case 'clear':
      return EMPTY
    default:
      throw new Error(`unknown action ${action.type}`)
  }
}
