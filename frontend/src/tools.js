import { stem } from './format.js'
import { orderProblem, pagesProblem, readPages } from './pages.js'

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
 * The tools and their pages. What a tool takes and whether this person may use it comes from the
 * server (GET /api/web/tools); here is only what the page adds:
 *
 *   slug      its address, /tools/<slug>, and the key of its texts
 *   line      its line on the map
 *   start     the values its form opens with: start(files, conversions)
 *   options   the form's values as the tool's options: options(values, files)
 *   problem   what is wrong with the values, as {key, ...values} for `problems.<key>`:
 *             problem(values, files, limits); a tool without one takes any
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
    options: (v, [file]) => ({
      target_format: v.target,
      output_name: v.name.trim() || stem(file.name),
      allow_quality_loss: !v.keepLayout,
    }),
  },
  {
    slug: 'extract-text',
    name: 'extract_text',
    line: 'convert',
    accepts: (format, conversions) => format === 'md' || Boolean(conversions[format]?.includes('md')),
    start: () => ({}),
    options: () => ({ max_chars: 0 }),
  },
  {
    slug: 'ocr-pdf',
    name: 'pdf_ocr',
    line: 'convert',
    start: () => ({ languages: 'chi_tra+eng' }),
    options: (v) => ({ languages: v.languages }),
  },
  {
    slug: 'pdf-to-images',
    name: 'pdf_to_images',
    line: 'convert',
    start: () => ({ format: 'png', dpi: '150', pages: '' }),
    options: (v) => ({ image_format: v.format, dpi: Number(v.dpi), pages: v.pages.trim() }),
    problem: (v, [file], limits) => {
      const wrong = pagesProblem(v.pages, file)
      if (wrong || !file.pages) return wrong
      const count = v.pages.trim() ? new Set(readPages(v.pages, file.pages).pages).size : file.pages
      return count > limits.max_render_pages ? { key: 'too_many_images', most: limits.max_render_pages } : null
    },
  },
  {
    slug: 'images-to-pdf',
    name: 'images_to_pdf',
    line: 'convert',
    start: () => ({ size: 'fit', orientation: 'auto' }),
    options: (v) => ({ page_size: v.size, orientation: v.orientation }),
  },
  {
    slug: 'merge',
    name: 'pdf_merge',
    line: 'pages',
    start: () => ({ name: '', bookmarks: true }),
    options: (v) => ({ output_name: v.name.trim() || null, bookmarks: v.bookmarks }),
  },
  {
    slug: 'split',
    name: 'pdf_split',
    line: 'pages',
    start: () => ({ each: '1' }),
    options: (v) => ({ pages_per_file: Number(v.each) }),
    problem: (v, [file], limits) => {
      const each = Number(v.each)
      if (!Number.isInteger(each) || each < 1) return { key: 'whole_number' }
      const most = limits.max_split_files
      return file.pages && Math.ceil(file.pages / each) > most ? { key: 'too_many_parts', most, least: Math.ceil(file.pages / most) } : null
    },
  },
  {
    slug: 'extract-pages',
    name: 'pdf_extract_pages',
    line: 'pages',
    start: () => ({ pages: '' }),
    options: (v) => ({ pages: v.pages.trim() }),
    problem: (v, [file]) => pagesProblem(v.pages, file, { required: true }),
  },
  {
    slug: 'delete-pages',
    name: 'pdf_delete_pages',
    line: 'pages',
    start: () => ({ pages: '' }),
    options: (v) => ({ pages: v.pages.trim() }),
    problem: (v, [file]) => {
      const wrong = pagesProblem(v.pages, file, { required: true })
      if (wrong || !file.pages) return wrong
      return new Set(readPages(v.pages, file.pages).pages).size === file.pages ? { key: 'pages_all' } : null
    },
  },
  {
    slug: 'reorder',
    name: 'pdf_reorder_pages',
    line: 'pages',
    start: () => ({ order: '' }),
    options: (v) => ({ order: v.order.trim() }),
    problem: (v, [file]) => orderProblem(v.order, file),
  },
  {
    slug: 'rotate',
    name: 'pdf_rotate',
    line: 'pages',
    start: () => ({ degrees: '90', pages: '' }),
    options: (v) => ({ degrees: Number(v.degrees), pages: v.pages.trim() }),
    problem: (v, [file]) => pagesProblem(v.pages, file),
  },
  {
    slug: 'compress',
    name: 'pdf_compress',
    line: 'finish',
    start: () => ({ level: 'balanced' }),
    options: (v) => ({ level: v.level }),
  },
  {
    slug: 'watermark',
    name: 'pdf_watermark',
    line: 'finish',
    start: () => ({ kind: 'text', text: '', image: null, position: 'diagonal', opacity: 30, color: '#808080',
                    fontSize: 48, scale: 50, pages: '' }),
    options: (v) => ({
      ...(v.kind === 'text'
        ? { text: v.text.trim(), color: v.color, font_size: Number(v.fontSize) }
        : { watermark_image: v.image.base64, image_scale: v.scale / 100 }),
      position: v.position,
      opacity: v.opacity / 100,
      pages: v.pages.trim(),
    }),
    problem: (v, [file], limits) => {
      if (v.kind === 'text' && !v.text.trim()) return { key: 'watermark_text' }
      if (v.kind === 'text' && v.text.trim().length > limits.max_text_chars) return { key: 'text_too_long', most: limits.max_text_chars }
      if (v.kind === 'image' && !v.image) return { key: 'watermark_image' }
      if (v.kind === 'image' && v.image.size > limits.max_watermark_image_mb * 1024 * 1024) {
        return { key: 'image_too_large', mb: limits.max_watermark_image_mb }
      }
      return pagesProblem(v.pages, file)
    },
  },
  {
    slug: 'page-numbers',
    name: 'pdf_page_numbers',
    line: 'finish',
    start: () => ({ format: '{page}', position: 'bottom-center', first: '1', skipFirst: false, header: '', footer: '', pages: '' }),
    options: (v) => ({
      number_format: v.format,
      number_position: v.position,
      start_number: Number(v.first),
      skip_first_page: v.skipFirst,
      header_text: v.header.trim(),
      footer_text: v.footer.trim(),
      // The server refuses a header or footer in the page number's place.
      header_align: v.position === 'top-center' ? 'left' : 'center',
      footer_align: v.position === 'bottom-left' ? 'right' : 'left',
      pages: v.pages.trim(),
    }),
    problem: (v, [file], limits) => {
      if (!v.format && !v.header.trim() && !v.footer.trim()) return { key: 'nothing_to_add' }
      if (Math.max(v.header.trim().length, v.footer.trim().length) > limits.max_text_chars) {
        return { key: 'text_too_long', most: limits.max_text_chars }
      }
      if (!v.first || !Number.isInteger(Number(v.first))) return { key: 'whole_number' }
      return pagesProblem(v.pages, file)
    },
  },
  {
    slug: 'protect',
    name: 'pdf_protect',
    line: 'protect',
    start: () => ({ password: '', owner: '', print: true, copy: true, modify: true, annotate: true, fill: true }),
    options: (v) => ({
      password: v.password,
      owner_password: restricts(v) ? v.owner : '',
      allow_print: v.print,
      allow_copy: v.copy,
      allow_modify: v.modify,
      allow_annotate: v.annotate,
      allow_fill_forms: v.fill,
    }),
    problem: (v) => {
      if (!v.password && !restricts(v)) return { key: 'password' }
      if (restricts(v) && !v.owner) return { key: 'owner_password' }
      return restricts(v) && v.owner === v.password ? { key: 'same_passwords' } : null
    },
  },
  {
    slug: 'unlock',
    name: 'pdf_unlock',
    line: 'protect',
    start: () => ({ password: '' }),
    options: (v) => ({ password: v.password }),
    problem: (v) => (v.password ? null : { key: 'password' }),
  },
  {
    slug: 'info',
    name: 'pdf_metadata',
    line: 'protect',
    start: () => ({ password: '' }),
    options: (v) => ({ password: v.password }),
  },
  {
    slug: 'clean',
    name: 'pdf_strip_metadata',
    line: 'protect',
    start: () => ({ authors: true, scripts: false, attachments: false }),
    options: (v) => ({ remove_annotation_authors: v.authors, remove_javascript: v.scripts, remove_attachments: v.attachments }),
  },
  {
    slug: 'inspect',
    name: 'inspect_document',
    line: 'protect',
    accepts: () => true,
    start: () => ({}),
    options: () => ({}),
  },
]

/** Whether the permissions chosen for `protect` take anything away. */
export const restricts = (v) => !(v.print && v.copy && v.modify && v.annotate && v.fill)

export const toolBySlug = (slug) => TOOLS.find((tool) => tool.slug === slug)
export const toolByName = (name) => TOOLS.find((tool) => tool.name === name)

/** The server names the formats it converts; a ZIP is not one, but images_to_pdf takes it. */
const formatOf = (file) => file.format ?? (/\.zip$/i.test(file.name) ? 'zip' : null)

const accepts = (tool, offer, file, conversions) =>
  tool.accepts ? tool.accepts(formatOf(file), conversions) : offer.input_formats.includes(formatOf(file))

/**
 * Why the tool cannot run on these files yet, or null when it can.
 * `offer` is the server's entry for the tool.
 */
export function obstacle(tool, offer, files, conversions) {
  const wrong = files.find((f) => !accepts(tool, offer, f, conversions))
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
