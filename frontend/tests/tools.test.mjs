import assert from 'node:assert/strict'
import { test } from 'node:test'
import { saved, size, stem } from '../src/format.js'
import { fits, groupFormats, obstacle, toolBySlug } from '../src/tools.js'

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
