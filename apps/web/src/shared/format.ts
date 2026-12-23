import type { AppLanguage } from './i18n'

function normalizeLang(language: string): AppLanguage {
  return language.startsWith('fa') ? 'fa' : 'en'
}

export function formatCount(value: number, language: string): string {
  return new Intl.NumberFormat(normalizeLang(language)).format(value)
}

export function formatBytes(bytes: number, language: string): string {
  const lang = normalizeLang(language)
  const num = new Intl.NumberFormat(lang).format(bytes)
  return lang === 'fa' ? `${num} بایت` : `${num} bytes`
}

export function formatPercent(ratio: number, language: string, fractionDigits = 1): string {
  return new Intl.NumberFormat(normalizeLang(language), {
    style: 'percent',
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  }).format(ratio)
}

export function formatDateTime(
  value: Date | number | string | null | undefined,
  language: string,
  options: Intl.DateTimeFormatOptions = { dateStyle: 'medium', timeStyle: 'short' },
): string {
  if (value === null || value === undefined || value === '') return '—'
  const date = value instanceof Date ? value : new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat(normalizeLang(language), options).format(date)
}
