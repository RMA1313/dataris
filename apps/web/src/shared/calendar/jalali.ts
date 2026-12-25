/**
 * Pure, zero-dependency Gregorian <-> Jalali (Solar Hijri) calendar utilities.
 * Uses the standard 33-year/Borkowski arithmetic conversion (accurate across
 * year/month boundaries including leap Esfand 30 and Nowruz).
 */

export type CalendarSystem = 'jalali' | 'gregorian'

export interface SimpleDate {
  year: number
  month: number // 1-12
  day: number // 1-31
}

export const JALALI_MONTHS_FA = [
  'فروردین',
  'اردیبهشت',
  'خرداد',
  'تیر',
  'مرداد',
  'شهریور',
  'مهر',
  'آبان',
  'آذر',
  'دی',
  'بهمن',
  'اسفند',
] as const

export const JALALI_MONTHS_EN = [
  'Farvardin',
  'Ordibehesht',
  'Khordad',
  'Tir',
  'Mordad',
  'Shahrivar',
  'Mehr',
  'Aban',
  'Azar',
  'Dey',
  'Bahman',
  'Esfand',
] as const

export const GREGORIAN_MONTHS_EN = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
] as const

export const GREGORIAN_MONTHS_FA = [
  'ژانویه',
  'فوریه',
  'مارس',
  'آوریل',
  'مه',
  'ژوئن',
  'ژوئیه',
  'اوت',
  'سپتامبر',
  'اکتبر',
  'نوامبر',
  'دسامبر',
] as const

export const WEEKDAY_KEYS = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'] as const
export type CalendarWeekdayKey = (typeof WEEKDAY_KEYS)[number]

function div(a: number, b: number): number {
  return ~~(a / b)
}

function mod(a: number, b: number): number {
  return a - ~~(a / b) * b
}

function jalCal(jy: number): { leap: number; gy: number; march: number } {
  const breaks = [
    -61, 9, 38, 199, 426, 686, 756, 818, 1111, 1181, 1210,
    1635, 2060, 2097, 2192, 2262, 2324, 2394, 2456, 3178,
  ]
  const gy = jy + 621
  let leapJ = -14
  let jp = breaks[0]
  let jump = 0
  for (let i = 1; i < breaks.length; i++) {
    const jm = breaks[i]
    jump = jm - jp
    if (jy < jm) break
    leapJ = leapJ + div(jump, 33) * 8 + div(mod(jump, 33), 4)
    jp = jm
  }
  let n = jy - jp
  leapJ = leapJ + div(n, 33) * 8 + div(mod(n, 33) + 3, 4)
  if (mod(jump, 33) === 4 && jump - n === 4) leapJ += 1
  const leapG = div(gy, 4) - div((div(gy, 100) + 1) * 3, 4) - 150
  const march = 20 + leapJ - leapG
  if (jump - n < 6) n = n - jump + div(jump + 4, 33) * 33
  let leap = mod(mod(n + 1, 33) - 1, 4)
  if (leap === -1) leap = 4
  return { leap, gy, march }
}

function g2d(gy: number, gm: number, gd: number): number {
  let d =
    div((gy + div(gm - 8, 6) + 100100) * 1461, 4) +
    div(153 * mod(gm + 9, 12) + 2, 5) +
    gd -
    34840408
  d = d - div(div(gy + 100100 + div(gm - 8, 6), 100) * 3, 4) + 752
  return d
}

function d2g(jdn: number): SimpleDate {
  let j = 4 * jdn + 139361631
  j = j + div(div(4 * jdn + 183187720, 146097) * 3, 4) * 4 - 3908
  const i = div(mod(j, 1461), 4) * 5 + 308
  const gd = div(mod(i, 153), 5) + 1
  const gm = mod(div(i, 153), 12) + 1
  const gy = div(j, 1461) - 100100 + div(8 - gm, 6)
  return { year: gy, month: gm, day: gd }
}

function j2d(jy: number, jm: number, jd: number): number {
  const r = jalCal(jy)
  return g2d(r.gy, 3, r.march) + (jm - 1) * 31 - div(jm, 7) * (jm - 7) + jd - 1
}

function d2j(jdn: number): SimpleDate {
  const g = d2g(jdn)
  let jy = g.year - 621
  const r = jalCal(jy)
  const jdn1f = g2d(g.year, 3, r.march)
  let k = jdn - jdn1f
  if (k >= 0) {
    if (k <= 185) {
      return { year: jy, month: 1 + div(k, 31), day: mod(k, 31) + 1 }
    }
    k -= 186
  } else {
    jy -= 1
    k += 179
    if (r.leap === 1) k += 1
  }
  return { year: jy, month: 7 + div(k, 30), day: mod(k, 30) + 1 }
}

export function isJalaliLeapYear(jy: number): boolean {
  return jalCal(jy).leap === 0
}

export function isGregorianLeapYear(gy: number): boolean {
  return (gy % 4 === 0 && gy % 100 !== 0) || gy % 400 === 0
}

export function daysInJalaliMonth(jy: number, jm: number): number {
  if (jm <= 6) return 31
  if (jm <= 11) return 30
  return isJalaliLeapYear(jy) ? 30 : 29
}

export function daysInGregorianMonth(gy: number, gm: number): number {
  if (gm === 2) return isGregorianLeapYear(gy) ? 29 : 28
  if ([4, 6, 9, 11].includes(gm)) return 30
  return 31
}

export function gregorianToJalali(gy: number, gm: number, gd: number): SimpleDate {
  return d2j(g2d(gy, gm, gd))
}

export function jalaliToGregorian(jy: number, jm: number, jd: number): SimpleDate {
  return d2g(j2d(jy, jm, jd))
}

export function parseYmd(ymd: string): SimpleDate {
  const [y, m, d] = ymd.slice(0, 10).split('-').map(Number)
  return { year: y || 2026, month: m || 1, day: d || 1 }
}

export function formatYmd(date: SimpleDate): string {
  return `${String(date.year).padStart(4, '0')}-${String(date.month).padStart(2, '0')}-${String(date.day).padStart(2, '0')}`
}

export function addDaysYmd(ymd: string, delta: number): string {
  const { year, month, day } = parseYmd(ymd)
  const dt = new Date(Date.UTC(year, month - 1, day + delta))
  return dt.toISOString().slice(0, 10)
}

export function weekdayKeyForYmd(ymd: string): CalendarWeekdayKey {
  const { year, month, day } = parseYmd(ymd)
  const dt = new Date(Date.UTC(year, month - 1, day))
  return WEEKDAY_KEYS[dt.getUTCDay()]
}

export function diffDaysYmd(fromYmd: string, toYmd: string): number {
  const a = parseYmd(fromYmd)
  const b = parseYmd(toYmd)
  const msA = Date.UTC(a.year, a.month - 1, a.day)
  const msB = Date.UTC(b.year, b.month - 1, b.day)
  return Math.round((msB - msA) / 86_400_000)
}

export function getStartOfWeekYmd(ymd: string, weekStartsOn: CalendarWeekdayKey): string {
  const current = WEEKDAY_KEYS.indexOf(weekdayKeyForYmd(ymd))
  const start = WEEKDAY_KEYS.indexOf(weekStartsOn)
  const diff = (current - start + 7) % 7
  return addDaysYmd(ymd, -diff)
}

export function toPersianDigits(input: string | number): string {
  return String(input).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)])
}

export function formatDateForCalendar(
  ymd: string,
  calendar: CalendarSystem,
  language: string,
  style: 'short' | 'full' = 'short',
): string {
  const g = parseYmd(ymd)
  const isFa = !language.startsWith('en')
  if (calendar === 'jalali') {
    const j = gregorianToJalali(g.year, g.month, g.day)
    const monthName = isFa ? JALALI_MONTHS_FA[j.month - 1] : JALALI_MONTHS_EN[j.month - 1]
    const text = style === 'full' ? `${j.day} ${monthName} ${j.year}` : `${j.day} ${monthName}`
    return isFa ? toPersianDigits(text) : text
  }
  const monthName = isFa ? GREGORIAN_MONTHS_FA[g.month - 1] : GREGORIAN_MONTHS_EN[g.month - 1]
  const text = style === 'full' ? `${g.day} ${monthName} ${g.year}` : `${g.day} ${monthName}`
  return isFa ? toPersianDigits(text) : text
}

export function formatMonthHeading(ymd: string, calendar: CalendarSystem, language: string): string {
  const g = parseYmd(ymd)
  const isFa = !language.startsWith('en')
  if (calendar === 'jalali') {
    const j = gregorianToJalali(g.year, g.month, g.day)
    const mName = isFa ? JALALI_MONTHS_FA[j.month - 1] : JALALI_MONTHS_EN[j.month - 1]
    return isFa ? toPersianDigits(`${mName} ${j.year}`) : `${mName} ${j.year}`
  }
  const mName = isFa ? GREGORIAN_MONTHS_FA[g.month - 1] : GREGORIAN_MONTHS_EN[g.month - 1]
  return isFa ? toPersianDigits(`${mName} ${g.year}`) : `${mName} ${g.year}`
}

export function shiftMonthYmd(ymd: string, delta: number, calendar: CalendarSystem): string {
  const g = parseYmd(ymd)
  if (calendar === 'jalali') {
    const j = gregorianToJalali(g.year, g.month, g.day)
    let ny = j.year
    let nm = j.month + delta
    while (nm > 12) {
      nm -= 12
      ny += 1
    }
    while (nm < 1) {
      nm += 12
      ny -= 1
    }
    const maxDay = daysInJalaliMonth(ny, nm)
    return formatYmd(jalaliToGregorian(ny, nm, Math.min(j.day, maxDay)))
  }
  let ny = g.year
  let nm = g.month + delta
  while (nm > 12) {
    nm -= 12
    ny += 1
  }
  while (nm < 1) {
    nm += 12
    ny -= 1
  }
  const maxDay = daysInGregorianMonth(ny, nm)
  return formatYmd({ year: ny, month: nm, day: Math.min(g.day, maxDay) })
}

export function getMonthGridDays(
  anchorYmd: string,
  calendar: CalendarSystem,
  weekStartsOn: CalendarWeekdayKey,
): Array<{ ymd: string; displayDay: number; inMonth: boolean }> {
  const g = parseYmd(anchorYmd)
  let firstYmd: string
  let totalDays: number
  if (calendar === 'jalali') {
    const j = gregorianToJalali(g.year, g.month, g.day)
    firstYmd = formatYmd(jalaliToGregorian(j.year, j.month, 1))
    totalDays = daysInJalaliMonth(j.year, j.month)
  } else {
    firstYmd = formatYmd({ year: g.year, month: g.month, day: 1 })
    totalDays = daysInGregorianMonth(g.year, g.month)
  }

  const startYmd = getStartOfWeekYmd(firstYmd, weekStartsOn)
  const leading = diffDaysYmd(startYmd, firstYmd)
  const totalCells = Math.ceil((leading + totalDays) / 7) * 7
  const cells: Array<{ ymd: string; displayDay: number; inMonth: boolean }> = []
  for (let i = 0; i < totalCells; i++) {
    const ymd = addDaysYmd(startYmd, i)
    const cg = parseYmd(ymd)
    const displayDay = calendar === 'jalali' ? gregorianToJalali(cg.year, cg.month, cg.day).day : cg.day
    const inMonth = i >= leading && i < leading + totalDays
    cells.push({ ymd, displayDay, inMonth })
  }
  return cells
}

export function formatIsoTimestampInTimezone(
  iso: string,
  timezone: string,
  language: string,
): string {
  try {
    const dt = new Date(iso)
    if (Number.isNaN(dt.getTime())) return iso
    const locale = language.startsWith('en') ? 'en-US' : 'fa-IR'
    return new Intl.DateTimeFormat(locale, {
      timeZone: timezone,
      hour: '2-digit',
      minute: '2-digit',
      hour12: false,
    }).format(dt)
  } catch {
    return iso.slice(11, 16)
  }
}

export function extractLocalYmdInTimezone(iso: string, timezone: string): string {
  if (!iso.includes('T')) return iso.slice(0, 10)
  try {
    const dt = new Date(iso)
    if (Number.isNaN(dt.getTime())) return iso.slice(0, 10)
    const parts = new Intl.DateTimeFormat('en-CA', {
      timeZone: timezone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).formatToParts(dt)
    const y = parts.find((p) => p.type === 'year')?.value ?? '2026'
    const m = parts.find((p) => p.type === 'month')?.value ?? '12'
    const d = parts.find((p) => p.type === 'day')?.value ?? '20'
    return `${y}-${m}-${d}`
  } catch {
    return iso.slice(0, 10)
  }
}
