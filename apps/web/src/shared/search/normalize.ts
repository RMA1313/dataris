const ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩'
const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹'

/**
 * Normalizes Persian, Arabic, and Latin text for consistent client-side search matching:
 * - Maps Arabic Yeh/Kaf/Ta-Marbuta to Persian forms
 * - Converts Persian & Arabic-Indic digits to Latin digits
 * - Replaces ZWNJ (half-space) with regular space
 * - Strips combining diacritics
 * - Collapses whitespace and lowercases
 */
export function normalizeSearchText(input: string): string {
  if (!input) return ''
  const out = input
    .replace(/[\u064B-\u065F\u0670]/g, '')
    .replace(/[يیى]/g, 'ی')
    .replace(/[كک]/g, 'ک')
    .replace(/ة/g, 'ه')
    .replace(/أ|إ|آ/g, 'ا')
    .replace(/ؤ/g, 'و')
    .replace(/ئ/g, 'ی')
    .replace(/\u200c/g, ' ')

  let digitsNormalized = ''
  for (let i = 0; i < out.length; i++) {
    const ch = out[i]
    const pIdx = PERSIAN_DIGITS.indexOf(ch)
    if (pIdx !== -1) {
      digitsNormalized += String(pIdx)
      continue
    }
    const aIdx = ARABIC_DIGITS.indexOf(ch)
    if (aIdx !== -1) {
      digitsNormalized += String(aIdx)
      continue
    }
    digitsNormalized += ch
  }

  return digitsNormalized.replace(/\s+/g, ' ').trim().toLowerCase()
}

export function matchesSearchQuery(query: string, ...fields: (string | null | undefined)[]): boolean {
  const needle = normalizeSearchText(query)
  if (!needle) return true
  const combined = fields
    .filter((field): field is string => Boolean(field))
    .map((field) => normalizeSearchText(field))
    .join(' ')
  if (!combined) return false
  return needle.split(' ').every((token) => combined.includes(token))
}
