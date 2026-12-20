import { beforeEach, describe, expect, it } from 'vitest'
import i18n, { languageStorageKey } from './i18n'

describe('application language', () => {
  beforeEach(() => {
    localStorage.removeItem(languageStorageKey)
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
})
