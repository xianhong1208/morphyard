import { stem } from './format.js'

/** The four lines of the map, in order. */
export const LINES = ['convert', 'pages', 'finish', 'protect']

/** How the formats are grouped when choosing one; the order is the order on the page. */
export const FORMAT_GROUPS = {
  documents: ['pdf', 'docx', 'odt', 'rtf', 'doc', 'epub'],
  sheets: ['xlsx', 'csv', 'ods', 'xls', 'tsv'],
  slides: ['pptx', 'odp', 'ppt'],
  images: ['png', 'jpg', 'webp', 'tiff', 'gif', 'bmp'],
  text: ['md', 'txt', 'html', 'rst', 'tex', 'json'],
}

/** The formats of a list by group; one that no group knows goes last, so it can still be chosen. */
export function groupFormats(formats) {
  const known = Object.values(FORMAT_GROUPS).flat()
  const groups = Object.entries(FORMAT_GROUPS)
    .map(([group, all]) => [group, all.filter((f) => formats.includes(f))])
  groups.push(['other', formats.filter((f) => !known.includes(f))])
  return groups.filter(([, list]) => list.length)
}

/**
 * The tools that have a page. What a tool takes and whether this person may use it comes from the
 * server (GET /api/web/tools); here is only what the page adds:
 *
 *   slug      its address, /tools/<slug>, and the key of its texts
 *   line      its line on the map
 *   start     the values its form opens with
 *   options   the form's values as the tool's options
 *   accepts   for a tool whose formats the server does not list as `input_formats`
 */
export const TOOLS = [
  {
    slug: 'convert',
    name: 'convert_document',
    line: 'convert',
    accepts: (format, conversions) => Boolean(conversions[format]?.length),
    start: ([file], conversions) => {
      const targets = conversions[file?.format] ?? []
      const target = ['pdf', 'docx', 'xlsx'].find((f) => targets.includes(f)) ?? targets[0]
      return { target, name: file ? stem(file.name) : '', keepLayout: false }
    },
    options: (values, [file]) => ({
      target_format: values.target,
      output_name: values.name.trim() || stem(file.name),
      allow_quality_loss: !values.keepLayout,
    }),
  },
  {
    slug: 'merge',
    name: 'pdf_merge',
    line: 'pages',
    start: () => ({ name: '', bookmarks: true }),
    options: (values) => ({ output_name: values.name.trim() || null, bookmarks: values.bookmarks }),
  },
  {
    slug: 'compress',
    name: 'pdf_compress',
    line: 'finish',
    start: () => ({ level: 'balanced' }),
    options: (values) => ({ level: values.level }),
  },
]

export const toolBySlug = (slug) => TOOLS.find((tool) => tool.slug === slug)
export const toolByName = (name) => TOOLS.find((tool) => tool.name === name)

const accepts = (tool, offer, format, conversions) =>
  tool.accepts ? tool.accepts(format, conversions) : offer.input_formats.includes(format)

/**
 * Why the tool cannot run on these files yet, or null when it can.
 * `offer` is the server's entry for the tool.
 */
export function obstacle(tool, offer, files, conversions) {
  const wrong = files.find((f) => !accepts(tool, offer, f.format, conversions))
  if (wrong) return { why: 'wrong_format', file: wrong }
  if (files.length > offer.max_files) return { why: 'too_many', count: offer.max_files }
  if (!files.length) return { why: 'no_file', count: offer.min_files }
  if (files.length < offer.min_files) return { why: 'too_few', count: offer.min_files }
  return null
}

/** Worth showing on the map for these files: it can run, or it can once more files are added. */
export function fits(tool, offer, files, conversions) {
  const why = obstacle(tool, offer, files, conversions)?.why
  return why !== 'wrong_format' && why !== 'too_many'
}
