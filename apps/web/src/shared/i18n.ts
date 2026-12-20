import i18n from 'i18next'
import { initReactI18next } from 'react-i18next'

export const resources = {
  en: {
    translation: {
      navigation: {
        overview: 'Overview',
        workspaces: 'Workspaces',
        dataCatalog: 'Data catalog',
        operations: 'Operations',
      },
      language: { label: 'Language', english: 'English', persian: 'فارسی' },
    },
  },
  fa: {
    translation: {
      navigation: {
        overview: 'نمای کلی',
        workspaces: 'فضاهای کاری',
        dataCatalog: 'فهرست داده',
        operations: 'عملیات',
      },
      language: { label: 'زبان', english: 'English', persian: 'فارسی' },
    },
  },
} as const

export const languageStorageKey = 'dataris-language'
export type AppLanguage = 'en' | 'fa'
export type Calendar = 'gregory' | 'persian'
const storedLanguage = typeof window === 'undefined' ? null : window.localStorage.getItem(languageStorageKey)
const initialLanguage = storedLanguage === 'en' || storedLanguage === 'fa' ? storedLanguage : 'fa'

void i18n.use(initReactI18next).init({
  resources,
  lng: initialLanguage,
  fallbackLng: 'en',
  interpolation: { escapeValue: false },
})

i18n.on('languageChanged', (language) => {
  if (typeof document !== 'undefined') {
    document.documentElement.lang = language
    document.documentElement.dir = language === 'fa' ? 'rtl' : 'ltr'
  }
  if (typeof window !== 'undefined') window.localStorage.setItem(languageStorageKey, language)
})

if (typeof document !== 'undefined') {
  document.documentElement.lang = initialLanguage
  document.documentElement.dir = initialLanguage === 'fa' ? 'rtl' : 'ltr'
}

export function formatNumber(value: number, language: AppLanguage, options?: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat(language, options).format(value)
}

export function formatDate(value: Date | number | string, language: AppLanguage, calendar: Calendar = 'gregory', options?: Intl.DateTimeFormatOptions): string {
  const date = value instanceof Date ? value : new Date(value)
  return new Intl.DateTimeFormat(language, { ...options, calendar }).format(date)
}

export default i18n
