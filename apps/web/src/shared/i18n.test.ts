import { beforeEach, describe, expect, it } from 'vitest'
import i18n, { formatDate, formatNumber, languageStorageKey } from './i18n'

describe('application language', () => {
  beforeEach(() => {
    localStorage.removeItem(languageStorageKey)
  })

  it('keeps Persian and English translation keys and interpolation placeholders in parity', () => {
    const english = i18n.getResourceBundle('en', 'translation')
    const persian = i18n.getResourceBundle('fa', 'translation')
    const flatten = (value: unknown, prefix = ''): Map<string, string> => {
      const entries = new Map<string, string>()
      if (typeof value === 'string') { entries.set(prefix, value); return entries }
      if (value && typeof value === 'object') {
        for (const [key, child] of Object.entries(value)) {
          for (const [path, text] of flatten(child, prefix ? `${prefix}.${key}` : key)) entries.set(path, text)
        }
      }
      return entries
    }
    const enEntries = flatten(english)
    const faEntries = flatten(persian)
    expect([...faEntries.keys()].sort()).toEqual([...enEntries.keys()].sort())
    const placeholders = (value: string) => [...value.matchAll(/{{-?\s*([^}\s]+)\s*}}/g)].map((match) => match[1]).sort()
    for (const [key, value] of enEntries) {
      expect(placeholders(faEntries.get(key) ?? ''), `placeholder mismatch for ${key}`).toEqual(placeholders(value))
    }
  })

  it('switches translated navigation, persists the choice, and updates document direction', async () => {
    await i18n.changeLanguage('fa')
    expect(i18n.t('navigation.overview')).toBe('نمای کلی')
    expect(document.documentElement).toHaveAttribute('lang', 'fa')
    expect(document.documentElement).toHaveAttribute('dir', 'rtl')
    expect(localStorage.getItem(languageStorageKey)).toBe('fa')

    await i18n.changeLanguage('en')
    expect(i18n.t('navigation.overview')).toBe('Overview')
    expect(document.documentElement).toHaveAttribute('lang', 'en')
    expect(document.documentElement).toHaveAttribute('dir', 'ltr')
    expect(localStorage.getItem(languageStorageKey)).toBe('en')
  })

  it('formats numbers and dates by locale with an explicit calendar', () => {
    expect(formatNumber(123456.7, 'en')).toBe('123,456.7')
    expect(formatNumber(123456.7, 'fa')).not.toBe('123,456.7')
    const date = new Date('2024-03-20T12:00:00Z')
    expect(formatDate(date, 'en', 'gregory', { timeZone: 'UTC', dateStyle: 'short' })).toBe('3/20/24')
    expect(formatDate(date, 'fa', 'persian', { timeZone: 'UTC', dateStyle: 'short' })).not.toBe(formatDate(date, 'fa', 'gregory', { timeZone: 'UTC', dateStyle: 'short' }))
  })
})
