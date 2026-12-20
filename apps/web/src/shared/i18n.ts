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

export default i18n
