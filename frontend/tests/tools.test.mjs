import assert from 'node:assert/strict'
import { test } from 'node:test'
import { saved, size, stem } from '../src/format.js'
import { TOOLS, fits, groupFormats, obstacle, toolBySlug } from '../src/tools.js'

const CONVERSIONS = { docx: ['doc', 'md', 'pdf'], pdf: ['docx', 'md'], csv: ['xlsx'], zip: [] }
const OFFERS = {
  convert: { min_files: 1, max_files: 1, input_formats: null },
  merge: { min_files: 2, max_files: 3, input_formats: ['pdf'] },
  compress: { min_files: 1, max_files: 1, input_formats: ['pdf'] },
}
const files = (...formats) => formats.map((format, i) => ({ file_id: `f${i}`, name: `合約.v${i}.${format}`, format }))
const why = (slug, list) => obstacle(toolBySlug(slug), OFFERS[slug], list, CONVERSIONS)?.why ?? null
const shown = (slug, list) => fits(toolBySlug(slug), OFFERS[slug], list, CONVERSIONS)
const options = (slug, list, change) => {
  const tool = toolBySlug(slug)
  return tool.options({ ...tool.start(list, CONVERSIONS), ...change }, list)
}

test('TC-WUI-020 what stops a tool from running on the files', () => {
  assert.equal(why('compress', files('pdf')), null)
  assert.equal(why('compress', files('docx')), 'wrong_format')
  assert.equal(why('compress', files('pdf', 'pdf')), 'too_many')
  assert.equal(why('compress', []), 'no_file')
  assert.equal(why('merge', files('pdf')), 'too_few')
  assert.equal(why('merge', files('pdf', 'pdf', 'pdf')), null)
  assert.equal(why('merge', files('pdf', 'pdf', 'pdf', 'pdf')), 'too_many')
  assert.equal(why('merge', files('pdf', 'docx')), 'wrong_format')
  assert.equal(why('convert', files('docx')), null)
  assert.equal(why('convert', files('zip')), 'wrong_format')
  assert.equal(why('convert', [{ ...files('x')[0], format: null }]), 'wrong_format')
})

test('TC-WUI-021 the map keeps a tool that only needs more files', () => {
  assert.ok(shown('merge', files('pdf')))
  assert.ok(!shown('merge', files('docx')))
  assert.ok(!shown('compress', files('pdf', 'pdf')))
})

test('TC-WUI-022 the options sent for each tool', () => {
  assert.deepEqual(options('convert', files('docx')),
    { target_format: 'pdf', output_name: '合約.v0', allow_quality_loss: true })
  assert.deepEqual(options('convert', files('pdf'), { target: 'md', name: ' final ', keepLayout: true }),
    { target_format: 'md', output_name: 'final', allow_quality_loss: false })
  assert.equal(options('convert', files('docx'), { name: ' ' }).output_name, '合約.v0')
  assert.deepEqual(options('merge', files('pdf', 'pdf')), { output_name: null, bookmarks: true })
  assert.deepEqual(options('compress', files('pdf')), { level: 'balanced' })
})

test('TC-WUI-023 a format no group knows can still be chosen', () => {
  assert.deepEqual(groupFormats(['new', 'txt', 'pdf']),
    [['documents', ['pdf']], ['text', ['txt']], ['other', ['new']]])
})

test('TC-WUI-024 names, sizes and savings', () => {
  assert.equal(stem('a.b.pdf'), 'a.b')
  assert.equal(stem('README'), 'README')
  assert.equal(stem('.env'), '.env')
  assert.equal(size(10), '1 KB')
  assert.equal(size(1.5 * 1024 * 1024), '1.5 MB')
  assert.equal(saved(200, 50), 75)
  assert.equal(saved(100, 120), 0)
})

const LIMITS = { max_split_files: 50, max_render_pages: 50, max_text_chars: 5, max_watermark_image_mb: 1 }
const pdf = (pages = 10) => [{ file_id: 'p', name: 'a.pdf', format: 'pdf', pages }]
const wrong = (slug, change, list = pdf()) => {
  const tool = toolBySlug(slug)
  return tool.problem?.({ ...tool.start(list, CONVERSIONS), ...change }, list, LIMITS)?.key ?? null
}

test('TC-WUI-040 every tool has one address, and what it opens with is either ready or asks for something', () => {
  assert.equal(new Set(TOOLS.map((tool) => tool.slug)).size, 19)
  assert.equal(new Set(TOOLS.map((tool) => tool.name)).size, 19)
  const asks = TOOLS.filter((tool) => wrong(tool.slug, {})).map((tool) => tool.slug)
  assert.deepEqual(asks, ['extract-pages', 'delete-pages', 'reorder', 'watermark', 'protect', 'unlock'])
})

test('TC-WUI-041 which files the new tools take', () => {
  const offer = (formats, max = 1) => ({ min_files: 1, max_files: max, input_formats: formats })
  const can = (slug, o, list) => obstacle(toolBySlug(slug), o, list, { docx: ['md'], png: ['bmp'] }) === null
  const zip = [{ file_id: 'z', name: 'photos.ZIP', format: null }]
  assert.ok(can('images-to-pdf', offer(['png', 'zip'], 20), zip))
  assert.ok(!can('merge', offer(['pdf'], 20), zip))
  assert.ok(can('extract-text', offer(null), files('docx')))
  assert.ok(can('extract-text', offer(null), files('md')))
  assert.ok(!can('extract-text', offer(null), files('png')))
  assert.ok(can('inspect', offer(null), zip))
})

test('TC-WUI-042 page tools check the pages before the run', () => {
  assert.equal(wrong('extract-pages', { pages: '2-4' }), null)
  assert.equal(wrong('extract-pages', { pages: ' , ' }), 'pages_empty')
  assert.equal(wrong('extract-pages', { pages: '9-11' }), 'pages_range')
  assert.equal(wrong('extract-pages', { pages: '900' }, pdf(null)), null)
  assert.equal(wrong('delete-pages', { pages: '1-9' }), null)
  assert.equal(wrong('delete-pages', { pages: '1-10,3' }), 'pages_all')
  assert.equal(wrong('rotate', { pages: 'x' }), 'pages_syntax')
  assert.equal(wrong('rotate', { pages: '' }), null)
  assert.equal(wrong('reorder', { order: 'reverse' }), null)
  assert.equal(wrong('reorder', { order: '1-9' }), 'order_misses')
  assert.equal(wrong('reorder', { order: '1-10,2' }), 'order_repeats')
})

test('TC-WUI-043 limits on how much one run may make', () => {
  assert.equal(wrong('split', { each: '1' }, pdf(50)), null)
  assert.equal(wrong('split', { each: '1' }, pdf(51)), 'too_many_parts')
  assert.equal(wrong('split', { each: '2' }, pdf(51)), null)
  for (const each of ['0', '1.5', '']) assert.equal(wrong('split', { each }), 'whole_number')
  assert.equal(wrong('pdf-to-images', {}, pdf(50)), null)
  assert.equal(wrong('pdf-to-images', {}, pdf(51)), 'too_many_images')
  assert.equal(wrong('pdf-to-images', { pages: '1-50,1' }, pdf(51)), null)
})

test('TC-WUI-044 watermark: text or picture, never both', () => {
  assert.equal(wrong('watermark', { text: '  ' }), 'watermark_text')
  assert.equal(wrong('watermark', { text: '123456' }), 'text_too_long')
  assert.equal(wrong('watermark', { kind: 'image' }), 'watermark_image')
  assert.equal(wrong('watermark', { kind: 'image', image: { size: 1024 * 1024 + 1 } }), 'image_too_large')
  const text = options('watermark', pdf(), { text: ' 草稿 ', image: { base64: 'x' } })
  assert.equal(text.text, '草稿')
  assert.equal(text.opacity, 0.3)
  assert.ok(!('watermark_image' in text))
  const image = options('watermark', pdf(), { kind: 'image', text: 'left over', image: { base64: 'x' } })
  assert.equal(image.watermark_image, 'x')
  assert.equal(image.image_scale, 0.5)
  assert.ok(!('text' in image))
})

test('TC-WUI-045 page numbers never share a place with the header or footer', () => {
  for (const position of ['top-left', 'top-center', 'top-right', 'bottom-left', 'bottom-center', 'bottom-right']) {
    const sent = options('page-numbers', pdf(), { position, header: 'h', footer: 'f' })
    assert.ok(![`top-${sent.header_align}`, `bottom-${sent.footer_align}`].includes(position), position)
  }
  assert.equal(wrong('page-numbers', { format: '' }), 'nothing_to_add')
  assert.equal(wrong('page-numbers', { format: '', footer: 'f' }), null)
  assert.equal(wrong('page-numbers', { first: '' }), 'whole_number')
  assert.equal(wrong('page-numbers', { header: '123456' }), 'text_too_long')
})

test('TC-WUI-046 passwords for protecting', () => {
  assert.equal(wrong('protect', { password: 'a' }), null)
  assert.equal(wrong('protect', { print: false }), 'owner_password')
  assert.equal(wrong('protect', { print: false, owner: 'a', password: 'a' }), 'same_passwords')
  assert.equal(wrong('protect', { print: false, owner: 'b' }), null)
  // An owner password typed before the limits were taken back is not sent: nobody would know of it.
  assert.equal(options('protect', pdf(), { password: 'a', owner: 'b' }).owner_password, '')
  assert.equal(options('protect', pdf(), { copy: false, owner: 'b' }).owner_password, 'b')
})
