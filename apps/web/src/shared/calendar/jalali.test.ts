import { describe, expect, it } from 'vitest'
import {
  addDaysYmd,
  daysInJalaliMonth,
  extractLocalYmdInTimezone,
  formatDateForCalendar,
  getMonthGridDays,
  getStartOfWeekYmd,
  gregorianToJalali,
  isJalaliLeapYear,
  jalaliToGregorian,
  shiftMonthYmd,
  weekdayKeyForYmd,
} from './jalali'

describe('Jalali / Gregorian calendar utilities', () => {
  it('converts anchor date 2026-12-20 accurately and round-trips', () => {
    const j = gregorianToJalali(2026, 12, 20)
    expect(j).toEqual({ year: 1405, month: 9, day: 29 })
    expect(jalaliToGregorian(j.year, j.month, j.day)).toEqual({ year: 2026, month: 12, day: 20 })
  })

  it('handles Nowruz and Gregorian Dec -> Jan year boundary accurately', () => {
    expect(gregorianToJalali(2026, 3, 21)).toEqual({ year: 1405, month: 1, day: 1 })
    expect(jalaliToGregorian(1405, 1, 1)).toEqual({ year: 2026, month: 3, day: 21 })

    const dec31 = gregorianToJalali(2026, 12, 31)
    const jan01 = gregorianToJalali(2027, 1, 1)
    expect(dec31).toEqual({ year: 1405, month: 10, day: 10 })
    expect(jan01).toEqual({ year: 1405, month: 10, day: 11 })
  })

  it('handles Jalali leap years (Esfand 30) correctly', () => {
    expect(isJalaliLeapYear(1403)).toBe(true)
    expect(daysInJalaliMonth(1403, 12)).toBe(30)
    expect(jalaliToGregorian(1403, 12, 30)).toEqual({ year: 2025, month: 3, day: 20 })
    expect(isJalaliLeapYear(1405)).toBe(false)
    expect(daysInJalaliMonth(1405, 12)).toBe(29)
  })

  it('shifts months across year boundaries and clamps day overflow', () => {
    expect(shiftMonthYmd('2026-12-20', 1, 'gregorian')).toBe('2027-01-20')
    expect(shiftMonthYmd('2026-01-31', 1, 'gregorian')).toBe('2026-02-28')

    const nextJalali = shiftMonthYmd('2026-12-20', 1, 'jalali')
    expect(gregorianToJalali(
      Number(nextJalali.slice(0, 4)),
      Number(nextJalali.slice(5, 7)),
      Number(nextJalali.slice(8, 10)),
    )).toEqual({ year: 1405, month: 10, day: 29 })
  })

  it('computes Saturday-start weeks and month grids divisible by 7', () => {
    expect(weekdayKeyForYmd('2026-12-20')).toBe('sun')
    expect(getStartOfWeekYmd('2026-12-20', 'sat')).toBe('2026-12-19')
    expect(addDaysYmd('2026-12-31', 1)).toBe('2027-01-01')

    const grid = getMonthGridDays('2026-12-20', 'jalali', 'sat')
    expect(grid.length % 7).toBe(0)
    expect(grid.filter((c) => c.inMonth)).toHaveLength(30)
  })

  it('distinguishes date-only values from timezone-shifted timestamps', () => {
    expect(extractLocalYmdInTimezone('2026-12-20', 'Asia/Tehran')).toBe('2026-12-20')
    expect(extractLocalYmdInTimezone('2026-12-20T22:00:00Z', 'UTC')).toBe('2026-12-20')
    expect(extractLocalYmdInTimezone('2026-12-20T22:00:00Z', 'Asia/Tehran')).toBe('2026-12-21')

    expect(formatDateForCalendar('2026-12-20', 'jalali', 'fa', 'full')).toContain('آذر')
    expect(formatDateForCalendar('2026-12-20', 'gregorian', 'en', 'full')).toBe('20 December 2026')
  })
})
