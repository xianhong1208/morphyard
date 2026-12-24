/**
 * Page ranges as the server reads them: '1-3,7,10-' (pdfops.parse_page_range) and, for a new order,
 * also '10-1' and 'reverse' (pdf_pages.parse_page_order). Checked here first, because the page can
 * say what is wrong next to the field. tests/fixtures/page_ranges.json holds both sides to the
 * same answers.
 *
 * `total` is null when the page count is not known (a PDF with a password): then only the way the
 * range is written is checked.
 *
 * Returns {pages: [1-based, ...] or null} or {problem, ...values}.
 */
export function readPages(text, total, { order = false } = {}) {
  if (order && text.trim().toLowerCase() === 'reverse') {
    return { pages: total && Array.from({ length: total }, (_, i) => total - i) }
  }
  const pages = []
  for (const entry of text.split(',').map((part) => part.trim()).filter(Boolean)) {
    const match = entry.match(/^(\d*)\s*-\s*(\d*)$|^(\d+)$/)
    if (!match || (order && entry === '-')) return { problem: 'pages_syntax', entry }
    const first = Number(match[3] ?? (match[1] || 1))
    const last = Number(match[3] ?? (match[2] || total || Infinity))
    if (first < 1 || last < 1 || (total && Math.max(first, last) > total)) {
      return { problem: 'pages_range', entry, total: total ?? '?' }
    }
    if (first > last && !order) return { problem: 'pages_backwards', entry }
    if (!total) continue
    const step = first <= last ? 1 : -1
    for (let page = first; page !== last + step; page += step) pages.push(page)
  }
  return { pages: total ? pages : null }
}

/** [1,2,3,7] -> '1-3, 7' */
export function shorten(pages) {
  const runs = []
  for (const page of [...pages].sort((a, b) => a - b)) {
    const run = runs.at(-1)
    if (run && page === run[1] + 1) run[1] = page
    else runs.push([page, page])
  }
  return runs.map(([from, to]) => (from === to ? from : `${from}-${to}`)).join(', ')
}

/** What is wrong with the pages to use, or null. */
export function pagesProblem(text, file, { required = false } = {}) {
  if (!text.trim()) return required ? { key: 'pages_empty' } : null
  const { problem, pages, ...values } = readPages(text, file.pages)
  if (problem) return { key: problem, ...values }
  return required && pages && !pages.length ? { key: 'pages_empty' } : null
}

/** What is wrong with a complete new order, or null. */
export function orderProblem(text, file) {
  if (!text.trim()) return { key: 'order_empty' }
  const { problem, pages, ...values } = readPages(text, file.pages, { order: true })
  if (problem) return { key: problem, ...values }
  if (!pages) return null
  const twice = [...new Set(pages.filter((page, i) => pages.indexOf(page) !== i))]
  if (twice.length) return { key: 'order_repeats', pages: shorten(twice) }
  const missing = Array.from({ length: file.pages }, (_, i) => i + 1).filter((page) => !pages.includes(page))
  return missing.length ? { key: 'order_misses', pages: shorten(missing) } : null
}
