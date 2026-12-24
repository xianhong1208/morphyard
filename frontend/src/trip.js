/**
 * What the person is working on.
 *
 *   files  the files on the table; one with `off` stays there but is not given to the next tool
 *   stops  how they came to be: first the files as uploaded ({tool: null}), then one stop per run
 *   at     the stop whose files are on the table. Going back keeps the later stops until a tool
 *          runs from here, like pages in a browser's history.
 */
export const EMPTY = { files: [], stops: [], at: 0 }

/** The files the next tool gets. */
export const chosen = (trip) => trip.files.filter((f) => !f.off)

/** Until the first run, the first stop is simply the uploaded files. */
function withFiles(trip, files) {
  if (trip.stops.length > 1) return { ...trip, files }
  return files.length ? { files, stops: [{ tool: null, files }], at: 0 } : EMPTY
}

export function tripReducer(trip, action) {
  const { files, stops, at } = trip
  switch (action.type) {
    case 'add':
      return withFiles(trip, [...files, action.file])
    case 'remove':
      return withFiles(trip, files.filter((f) => f.file_id !== action.id))
    case 'choose':  // one file, or all of them without an id
      return withFiles(trip, files.map((f) => (action.id && action.id !== f.file_id ? f : { ...f, off: !action.on })))
    case 'move': {
      const from = files.findIndex((f) => f.file_id === action.id)
      const to = from + action.by
      if (to < 0) return trip
      const moved = [...files]
      moved.splice(to, 0, ...moved.splice(from, 1))
      return withFiles(trip, moved)
    }
    case 'visit':
      return { ...trip, files: stops[action.stop].files, at: action.stop }
    case 'arrive': {
      const stop = { tool: action.tool, files: action.files, notices: action.notices, from: action.from }
      return { files: action.files, stops: [...stops.slice(0, at + 1), stop], at: at + 1 }
    }
    case 'clear':
      return EMPTY
    default:
      throw new Error(`unknown action ${action.type}`)
  }
}
