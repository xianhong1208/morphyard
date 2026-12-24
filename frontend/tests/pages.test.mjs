import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { orderProblem, readPages, shorten } from '../src/pages.js'

const CASES = JSON.parse(readFileSync(new URL('../../tests/fixtures/page_ranges.json', import.meta.url)))

test('TC-WUI-050 page ranges mean the same here as on the server', () => {
  for (const { text, total, pages } of CASES.ranges) {
    const read = readPages(text, total)
    assert.deepEqual(read.problem ? null : [...new Set(read.pages)], pages, `"${text}" of ${total}`)
  }
})

test('TC-WUI-051 so does a new order', () => {
  for (const { text, total, pages } of CASES.orders) {
    const refused = orderProblem(text, { pages: total }) !== null
    assert.deepEqual(refused ? null : readPages(text, total, { order: true }).pages, pages, `"${text}" of ${total}`)
  }
})

test('TC-WUI-052 without a page count only the way it is written is checked', () => {
  assert.equal(readPages('900-', null).problem, undefined)
  assert.equal(readPages('x', null).problem, 'pages_syntax')
  assert.equal(readPages('0', null).problem, 'pages_range')
  assert.equal(orderProblem('3,1', { pages: null }), null)
})

test('TC-WUI-053 pages are listed in short', () => {
  assert.equal(shorten([7, 1, 2, 3]), '1-3, 7')
})
