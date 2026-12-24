import { useEffect, useState } from 'react'

const MOVED = 'morphyard:moved'

/** The path of the address bar, kept up to date with links and the back button. */
export function usePath() {
  const [path, setPath] = useState(location.pathname)
  useEffect(() => {
    const read = () => setPath(location.pathname)
    addEventListener('popstate', read)
    addEventListener(MOVED, read)
    return () => {
      removeEventListener('popstate', read)
      removeEventListener(MOVED, read)
    }
  }, [])
  return path
}

export function go(path) {
  if (path !== location.pathname) history.pushState(null, '', path)
  dispatchEvent(new Event(MOVED))
  scrollTo(0, 0)
}

/** For a link inside the app: a plain click changes the page without loading it anew. */
export function follow(event) {
  if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  event.preventDefault()
  go(new URL(event.currentTarget.href).pathname)
}
