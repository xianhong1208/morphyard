import assert from 'node:assert/strict'
import { test } from 'node:test'
import { EMPTY, chosen, tripReducer } from '../src/trip.js'

const file = (id) => ({ file_id: id, name: `${id}.pdf`, format: 'pdf', size: 1 })
const ids = (files) => files.map((f) => f.file_id).join('')
const after = (...actions) => actions.reduce(tripReducer, EMPTY)
const add = (id) => ({ type: 'add', file: file(id) })
const arrive = (id, from) => ({ type: 'arrive', tool: 'pdf_merge', files: [file(id)], notices: [], from })

test('TC-WUI-010 files join in the order they come and can be moved and removed', () => {
  const three = [add('a'), add('b'), add('c')]
  assert.equal(ids(after(...three).files), 'abc')
  assert.equal(ids(after(...three, { type: 'move', id: 'c', by: -1 }).files), 'acb')
  assert.equal(ids(after(...three, { type: 'move', id: 'a', by: 1 }).files), 'bac')
  assert.equal(ids(after(...three, { type: 'move', id: 'a', by: -1 }).files), 'abc')
  assert.equal(ids(after(...three, { type: 'move', id: 'c', by: 1 }).files), 'abc')
  assert.equal(ids(after(...three, { type: 'remove', id: 'b' }).files), 'ac')
})

test('TC-WUI-011 the first stop follows the uploaded files; removing the last one starts over', () => {
  const trip = after(add('a'), add('b'))
  assert.equal(trip.stops.length, 1)
  assert.equal(ids(trip.stops[0].files), 'ab')
  assert.deepEqual(after(add('a'), { type: 'remove', id: 'a' }), EMPTY)
})

test('TC-WUI-012 a result becomes the next tool\'s file and a stop; the stops before it stay', () => {
  const trip = after(add('a'), add('b'), arrive('m', []))
  assert.equal(ids(trip.files), 'm')
  assert.deepEqual(trip.stops.map((s) => [s.tool, ids(s.files)]), [[null, 'ab'], ['pdf_merge', 'm']])
})

test('TC-WUI-013 files added to a result join the next run and change no stop', () => {
  const trip = after(add('a'), arrive('m', []), add('b'))
  assert.equal(ids(trip.files), 'mb')
  assert.deepEqual(trip.stops.map((s) => ids(s.files)), ['a', 'm'])
  const emptied = after(add('a'), arrive('m', []), { type: 'remove', id: 'm' })
  assert.equal(emptied.stops.length, 2)
  assert.deepEqual(tripReducer(emptied, { type: 'clear' }), EMPTY)
})

test('TC-WUI-014 a file can be left out of the next run without leaving the table', () => {
  const trip = after(add('a'), add('b'), add('c'), { type: 'choose', id: 'b', on: false })
  assert.equal(ids(chosen(trip)), 'ac')
  assert.equal(ids(trip.files), 'abc')
  const none = tripReducer(trip, { type: 'choose', on: false })
  assert.equal(ids(chosen(none)), '')
  assert.equal(ids(chosen(tripReducer(none, { type: 'choose', id: 'c', on: true }))), 'c')
  assert.equal(ids(chosen(tripReducer(none, { type: 'choose', on: true }))), 'abc')
})

test('TC-WUI-015 going back keeps the later stops until a tool runs from there', () => {
  const trip = after(add('a'), arrive('m', []), arrive('n', []))
  const back = tripReducer(trip, { type: 'visit', stop: 1 })
  assert.equal(ids(back.files), 'm')
  assert.equal(back.stops.length, 3)
  assert.equal(ids(tripReducer(back, { type: 'visit', stop: 2 }).files), 'n')
  const branched = tripReducer(back, arrive('x', []))
  assert.deepEqual(branched.stops.map((s) => ids(s.files)), ['a', 'm', 'x'])
  assert.equal(branched.at, 2)
})

test('TC-WUI-016 changing the uploaded files after going back to them rewrites no history', () => {
  const back = after(add('a'), arrive('m', []), { type: 'visit', stop: 0 }, add('b'))
  assert.equal(ids(back.files), 'ab')
  assert.deepEqual(back.stops.map((s) => ids(s.files)), ['a', 'm'])
})
