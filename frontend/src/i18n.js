import { createContext, useContext } from 'react'
import en from './locales/en.json' with { type: 'json' }
import zhTW from './locales/zh-TW.json' with { type: 'json' }

export const LANGUAGES = { en, 'zh-TW': zhTW }
const STORED = 'morphyard.language'

/** The language to start in: the one chosen before, else the browser's, else English. */
export function startLanguage(stored, preferred) {
  if (stored in LANGUAGES) return stored
  return /^zh\b/i.test(preferred[0] ?? '') ? 'zh-TW' : 'en'
}

const find = (words, key) => key.split('.').reduce((at, part) => at?.[part], words)

/**
 * The text for `key` with {name} filled in. A `count` of 1 uses `<key>_one` where there is one.
 * A {name} without a value stays as it is. Undefined when there is no such key.
 */
export function translate(language, key, values = {}) {
  const words = LANGUAGES[language]
  const text = (values.count === 1 ? find(words, `${key}_one`) : undefined) ?? find(words, key)
  return text?.replace(/\{(\w+)\}/g, (slot, name) => values[name] ?? slot)
}

export function readLanguage() {
  let stored = null
  try { stored = localStorage.getItem(STORED) } catch { /* storage is blocked: use the browser's */ }
  return startLanguage(stored, navigator.languages)
}

export function storeLanguage(language) {
  try { localStorage.setItem(STORED, language) } catch { /* the choice lasts until the page closes */ }
}

export const Language = createContext('en')

export function useText() {
  const language = useContext(Language)
  return (key, values) => translate(language, key, values)
}
