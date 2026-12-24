import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { test } from 'node:test'
import { LANGUAGES, startLanguage, translate } from '../src/i18n.js'
import { FORMAT_GROUPS, LINES, TOOLS } from '../src/tools.js'

const keys = (words, prefix = '') => Object.entries(words).flatMap(([key, value]) =>
  (typeof value === 'string' ? [prefix + key] : keys(value, `${prefix}${key}.`)))
const src = new URL('../src/', import.meta.url)
const code = readdirSync(src, { recursive: true }).filter((f) => /\.jsx?$/.test(f))
  .map((f) => readFileSync(new URL(f, src), 'utf8')).join('\n')
const inBoth = (key) => {
  for (const language of Object.keys(LANGUAGES)) assert.ok(translate(language, key), `${language} has no ${key}`)
}

test('TC-WUI-001 both languages have the same texts, none of them empty', () => {
  // A singular is a matter of the language: Chinese often needs none.
  const [en, zh] = ['en', 'zh-TW'].map((l) => keys(LANGUAGES[l]).filter((k) => !k.endsWith('_one')).sort())
  assert.deepEqual(en, zh)
  for (const language of Object.keys(LANGUAGES)) {
    for (const key of keys(LANGUAGES[language])) {
      assert.ok(translate(language, key), `${language} ${key} is empty`)
      if (key.endsWith('_one')) assert.ok(translate(language, key.slice(0, -4)), `${key} has no plural`)
    }
  }
})

test('TC-WUI-002 both languages fill in the same values', () => {
  const names = (text) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
  const raw = (language, key) => key.split('.').reduce((at, part) => at[part], LANGUAGES[language])
  for (const key of keys(LANGUAGES.en).filter((k) => !k.endsWith('_one'))) {
    assert.deepEqual(names(raw('en', key)), names(raw('zh-TW', key)), key)
  }
})

test('TC-WUI-003 every text the pages ask for exists', () => {
  const asked = [...code.matchAll(/\bt\('([\w.-]+)'/g)].map((m) => m[1])
  assert.ok(asked.length > 120)
  asked.forEach(inBoth)
  // Keys put together from a value
  LINES.forEach((line) => inBoth(`lines.${line}`))
  ;[...Object.keys(FORMAT_GROUPS), 'other'].forEach((group) => inBoth(`formats.${group}`))
  ;[...code.matchAll(/\bkey: '(\w+)'/g), ...code.matchAll(/\bproblem: '(\w+)'/g)].forEach((m) => inBoth(`problems.${m[1]}`))
  TOOLS.forEach(({ slug }) => { inBoth(`tools.${slug}.name`); inBoth(`tools.${slug}.about`) })
})

test('TC-WUI-004 one file uses the singular text, more use the plural', () => {
  assert.equal(translate('en', 'files.title', { count: 1 }), '1 file')
  assert.equal(translate('en', 'files.title', { count: 3 }), '3 files')
  assert.equal(translate('zh-TW', 'files.title', { count: 1 }), '1 個檔案')
  assert.doesNotMatch(translate('zh-TW', 'obstacles.no_file', { count: 1 }), /1/)
})

test('TC-WUI-005 the first language: the one chosen before, else the browser\'s, else English', () => {
  assert.equal(startLanguage('en', ['zh-TW']), 'en')
  assert.equal(startLanguage(null, ['zh-Hant-TW', 'en']), 'zh-TW')
  assert.equal(startLanguage(null, ['fr', 'zh-TW']), 'en')
  assert.equal(startLanguage('xx', []), 'en')
})

test('TC-WUI-006 a placeholder without a value stays: the page number style is sent to the server with it', () => {
  assert.equal(translate('en', 'tools.page-numbers.words'), 'Page {page} of {total}')
  assert.match(translate('zh-TW', 'tools.page-numbers.words'), /\{page\}.*\{total\}/)
})
