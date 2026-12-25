import { safeExternalUrl } from '../../shared/security/url'
import { normalizeSearchText } from '../../shared/search/normalize'
import type {
  AcquisitionRun,
  DerivedAcquisitionStatus,
  SourceTemporalCoverage,
  TemporalPrecision,
} from '../domain/types'

const SECRET_PARAM_PATTERN =
  /^(token|access_token|api_?key|key|secret|password|passwd|auth|bearer|signature|sig|x-amz-signature|x-amz-credential|x-amz-security-token|session|sid)$/i

export interface LocatorValidationResult {
  ok: boolean
  sanitized: string | null
  errorCode:
    | 'unsafe_scheme'
    | 'embedded_credentials'
    | 'secret_query_param'
    | 'invalid_url'
    | null
  hostname: string | null
}

/**
 * Strictly validates public source locators without making any network requests.
 * Rejects non-http(s) schemes, embedded user:pass@, and obvious secret/signed query parameters.
 */
export function validatePublicSourceLocator(raw: string | null | undefined): LocatorValidationResult {
  if (!raw || !raw.trim()) {
    return { ok: true, sanitized: null, errorCode: null, hostname: null }
  }
  const trimmed = raw.trim()
  if (/^(javascript|data|vbscript|file|ftp|blob):/i.test(trimmed) || trimmed.startsWith('//')) {
    return { ok: false, sanitized: null, errorCode: 'unsafe_scheme', hostname: null }
  }
  const checked = safeExternalUrl(trimmed)
  if (!checked) {
    return { ok: false, sanitized: null, errorCode: 'invalid_url', hostname: null }
  }
  let parsed: URL
  try {
    parsed = new URL(checked)
  } catch {
    return { ok: false, sanitized: null, errorCode: 'invalid_url', hostname: null }
  }
  if (parsed.username || parsed.password) {
    return { ok: false, sanitized: null, errorCode: 'embedded_credentials', hostname: null }
  }
  for (const key of parsed.searchParams.keys()) {
    if (SECRET_PARAM_PATTERN.test(key)) {
      return { ok: false, sanitized: null, errorCode: 'secret_query_param', hostname: null }
    }
  }
  return {
    ok: true,
    sanitized: checked,
    errorCode: null,
    hostname: parsed.hostname,
  }
}

export function deriveProvisionalTitleFromLocator(raw: string | null | undefined): string | null {
  const res = validatePublicSourceLocator(raw)
  if (!res.ok || !res.hostname) return null
  return res.hostname
}

export function normalizeLocatorForComparison(raw: string | null | undefined): string {
  const res = validatePublicSourceLocator(raw)
  if (!res.ok || !res.sanitized) return ''
  try {
    const parsed = new URL(res.sanitized)
    const path = parsed.pathname.replace(/\/+$/, '') || '/'
    const sortedParams = new URLSearchParams([...parsed.searchParams.entries()].sort())
    const qs = sortedParams.toString()
    return `${parsed.hostname.toLowerCase()}${path}${qs ? `?${qs}` : ''}`
  } catch {
    return ''
  }
}

export function deriveAcquisitionStatus(
  sourceId: string,
  runs: AcquisitionRun[],
): DerivedAcquisitionStatus {
  const related = runs.filter((r) => r.sourceId === sourceId)
  if (related.length === 0) return 'never_acquired'
  if (related.some((r) => r.status === 'running')) return 'acquisition_in_progress'
  if (related.some((r) => r.status === 'queued')) return 'acquisition_planned'
  const sorted = [...related].sort((a, b) => (b.startedAt > a.startedAt ? 1 : -1))
  if (sorted[0].status === 'failed') return 'last_acquisition_failed'
  return 'previously_acquired'
}

export type TemporalMatchKind = 'full' | 'overlap' | 'unknown' | 'no_match'

interface DaySpan {
  start: number
  end: number
}

function daysInMonth(year: number, month: number): number {
  if (month === 2) {
    const isLeap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0
    return isLeap ? 29 : 28
  }
  return [4, 6, 9, 11].includes(month) ? 30 : 31
}

function toDayIndex(year: number, month: number, day: number): number {
  // Deterministic UTC civil day index (works for any year 0001..9999 including Jalali numeric years 1300..1499).
  return Date.UTC(year, Math.max(0, month - 1), Math.min(daysInMonth(year, month), Math.max(1, day))) / 86_400_000
}

/**
 * Parses a temporal bound preserving year, quarter, month, day, and timestamp precision.
 * Returns null when the bound is unknown/unparseable rather than fabricating dates.
 */
export function parseTemporalBound(
  raw: string | null | undefined,
  side: 'start' | 'end',
  precisionHint?: TemporalPrecision,
): DaySpan | null {
  if (!raw) return null
  const s = raw.trim()
  if (!s) return null

  // ISO timestamp or YYYY-MM-DD
  const fullDay = s.match(/^(\d{4})-(\d{2})-(\d{2})/)
  if (fullDay) {
    const y = Number(fullDay[1])
    const m = Number(fullDay[2])
    const d = Number(fullDay[3])
    const idx = toDayIndex(y, m, d)
    return { start: idx, end: idx }
  }

  // Quarter: YYYY-Q1..Q4
  const qMatch = s.match(/^(\d{4})-Q([1-4])$/i)
  if (qMatch) {
    const y = Number(qMatch[1])
    const q = Number(qMatch[2])
    const sm = (q - 1) * 3 + 1
    const em = q * 3
    return { start: toDayIndex(y, sm, 1), end: toDayIndex(y, em, daysInMonth(y, em)) }
  }

  // Month: YYYY-MM
  const ym = s.match(/^(\d{4})-(\d{2})$/)
  if (ym) {
    const y = Number(ym[1])
    const m = Number(ym[2])
    return { start: toDayIndex(y, m, 1), end: toDayIndex(y, m, daysInMonth(y, m)) }
  }

  // Year only: YYYY
  const yOnly = s.match(/^(\d{4})$/)
  if (yOnly) {
    const y = Number(yOnly[1])
    if (precisionHint === 'day' || precisionHint === 'timestamp') {
      const idx = side === 'start' ? toDayIndex(y, 1, 1) : toDayIndex(y, 12, 31)
      return { start: idx, end: idx }
    }
    return { start: toDayIndex(y, 1, 1), end: toDayIndex(y, 12, 31) }
  }

  return null
}

function mergeDaySpans(spans: DaySpan[], allowAdjacentGapDays = 1): DaySpan[] {
  if (spans.length === 0) return []
  const sorted = [...spans].sort((a, b) => a.start - b.start || a.end - b.end)
  const merged: DaySpan[] = [{ ...sorted[0] }]
  for (let i = 1; i < sorted.length; i += 1) {
    const cur = sorted[i]
    const last = merged[merged.length - 1]
    // Merge overlapping or directly adjacent compatible intervals (e.g. 1990..2000 + 2001..2025)
    if (cur.start <= last.end + allowAdjacentGapDays) {
      last.end = Math.max(last.end, cur.end)
    } else {
      merged.push({ ...cur })
    }
  }
  return merged
}

function subtractSpans(base: DaySpan[], gaps: DaySpan[]): DaySpan[] {
  let result = [...base]
  for (const gap of gaps) {
    const next: DaySpan[] = []
    for (const seg of result) {
      if (gap.end < seg.start || gap.start > seg.end) {
        next.push(seg)
      } else {
        if (seg.start < gap.start) next.push({ start: seg.start, end: gap.start - 1 })
        if (seg.end > gap.end) next.push({ start: gap.end + 1, end: seg.end })
      }
    }
    result = next
  }
  return result
}

export interface DetailedTemporalCoverageResult {
  match: TemporalMatchKind
  coveredRatio: number | null
  effectiveSpans: DaySpan[]
  gapSpans: DaySpan[]
  hasUnknownBounds: boolean
}

/**
 * FP-06B corrected temporal coverage evaluation:
 * - Supports multiple disjoint, overlapping, and adjacent intervals.
 * - Subtracts explicit known gaps so a gap inside a spanning range NEVER reports `full`.
 * - Preserves year/quarter/month/day/timestamp precision.
 * - Never treats unknown/missing boundaries as confirmed absence or full coverage.
 */
export function evaluateTemporalCoverageDetailed(
  coverage: SourceTemporalCoverage | null | undefined,
  filterFrom?: string | null,
  filterTo?: string | null,
): DetailedTemporalCoverageResult {
  const emptyUnknown: DetailedTemporalCoverageResult = {
    match: 'unknown',
    coveredRatio: null,
    effectiveSpans: [],
    gapSpans: [],
    hasUnknownBounds: true,
  }
  if (!filterFrom && !filterTo) {
    if (!coverage || coverage.status === 'unknown' || coverage.intervals.length === 0) {
      return emptyUnknown
    }
  }
  if (!coverage || coverage.status === 'unknown' || coverage.intervals.length === 0) {
    return emptyUnknown
  }

  const reqStartSpan = filterFrom ? parseTemporalBound(filterFrom, 'start') : null
  const reqEndSpan = filterTo ? parseTemporalBound(filterTo, 'end') : null
  const reqStart = reqStartSpan ? reqStartSpan.start : toDayIndex(1, 1, 1)
  const reqEnd = reqEndSpan ? reqEndSpan.end : toDayIndex(9999, 12, 31)

  const rawSpans: DaySpan[] = []
  let hasUnknownBounds = false
  for (const iv of coverage.intervals) {
    const startSpan = parseTemporalBound(iv.startNorm ?? iv.startRaw, 'start', iv.precision)
    if (!startSpan) {
      hasUnknownBounds = true
      continue
    }
    let endDay: number
    if (iv.isOpenEnded) {
      endDay = toDayIndex(9999, 12, 31)
    } else {
      const endSpan = parseTemporalBound(iv.endNorm ?? iv.endRaw, 'end', iv.precision)
      if (!endSpan) {
        hasUnknownBounds = true
        // Open unknown end overlaps if start <= reqEnd, but cannot prove full coverage
        if (startSpan.start <= reqEnd) {
          rawSpans.push({ start: startSpan.start, end: startSpan.end })
        }
        continue
      }
      endDay = endSpan.end
    }
    if (endDay >= startSpan.start) {
      rawSpans.push({ start: startSpan.start, end: endDay })
    }
  }

  if (rawSpans.length === 0) {
    return emptyUnknown
  }

  const mergedBase = mergeDaySpans(rawSpans, 1)
  const gapSpans: DaySpan[] = []
  for (const g of coverage.knownGaps) {
    const gs = parseTemporalBound(g.startNorm, 'start')
    const ge = parseTemporalBound(g.endNorm ?? g.startNorm, 'end')
    if (gs && ge) {
      gapSpans.push({ start: gs.start, end: ge.end })
    }
  }
  const mergedGaps = mergeDaySpans(gapSpans, 0)
  const effectiveSpans = subtractSpans(mergedBase, mergedGaps)

  if (!filterFrom && !filterTo) {
    return {
      match: hasUnknownBounds ? 'overlap' : 'full',
      coveredRatio: null,
      effectiveSpans,
      gapSpans: mergedGaps,
      hasUnknownBounds,
    }
  }

  const clipped = effectiveSpans
    .map((seg) => ({ start: Math.max(seg.start, reqStart), end: Math.min(seg.end, reqEnd) }))
    .filter((seg) => seg.end >= seg.start)

  const clippedMerged = mergeDaySpans(clipped, 1)
  if (clippedMerged.length === 0) {
    return {
      match: hasUnknownBounds ? 'unknown' : 'no_match',
      coveredRatio: hasUnknownBounds ? null : 0,
      effectiveSpans,
      gapSpans: mergedGaps,
      hasUnknownBounds,
    }
  }

  const coveredDays = clippedMerged.reduce((sum, seg) => sum + (seg.end - seg.start + 1), 0)
  const totalDays = Math.max(1, reqEnd - reqStart + 1)
  const coversAll =
    !hasUnknownBounds &&
    clippedMerged.length === 1 &&
    clippedMerged[0].start <= reqStart &&
    clippedMerged[0].end >= reqEnd

  return {
    match: coversAll ? 'full' : 'overlap',
    coveredRatio: coversAll ? 1 : Math.min(0.9999, coveredDays / totalDays),
    effectiveSpans,
    gapSpans: mergedGaps,
    hasUnknownBounds,
  }
}

export function evaluateTemporalMatch(
  coverage: SourceTemporalCoverage | null | undefined,
  filterFrom?: string | null,
  filterTo?: string | null,
): TemporalMatchKind {
  return evaluateTemporalCoverageDetailed(coverage, filterFrom, filterTo).match
}

export interface SearchableSourceIndexEntry {
  sourceId: string
  codeNorm: string
  titleNorm: string
  originalTitleNorm: string
  acronymNorm: string
  altTitlesNorm: string[]
  publisherNorm: string
  platformNorm: string
  subjectsNorm: string
  keywordsNorm: string
  fieldsAndVarsNorm: string
  geoNorm: string
  hostNorm: string
  descNorm: string
  /** Optional precomputed corpus string for fast large-registry scanning. */
  corpusNorm?: string
}

/**
 * Deterministic relevance scoring (no AI claims):
 * Exact title/code/acronym hits rank strictly above weaker metadata matches.
 */
export function scoreSourceEntry(entry: SearchableSourceIndexEntry, rawQuery: string): number {
  const q = normalizeSearchText(rawQuery)
  if (!q) return 1
  const tokens = q.split(' ').filter(Boolean)
  const corpus =
    entry.corpusNorm ??
    [
      entry.codeNorm,
      entry.titleNorm,
      entry.originalTitleNorm,
      entry.acronymNorm,
      entry.altTitlesNorm.join(' '),
      entry.publisherNorm,
      entry.platformNorm,
      entry.subjectsNorm,
      entry.keywordsNorm,
      entry.fieldsAndVarsNorm,
      entry.geoNorm,
      entry.hostNorm,
      entry.descNorm,
    ].join(' ')

  if (!tokens.every((tok) => corpus.includes(tok))) return 0

  let score = 10
  if (entry.codeNorm === q || entry.titleNorm === q || entry.originalTitleNorm === q || entry.acronymNorm === q) {
    score += 100
  } else {
    if (entry.titleNorm.startsWith(q) || entry.originalTitleNorm.startsWith(q)) score += 60
    else if (entry.titleNorm.includes(q) || entry.originalTitleNorm.includes(q)) score += 40
    if (entry.acronymNorm.includes(q)) score += 45
    if (entry.codeNorm.includes(q)) score += 45
  }
  if (entry.altTitlesNorm.some((a) => a.includes(q))) score += 28
  if (entry.publisherNorm.includes(q)) score += 20
  if (entry.platformNorm.includes(q)) score += 16
  if (entry.fieldsAndVarsNorm.includes(q)) score += 22
  if (entry.subjectsNorm.includes(q) || entry.keywordsNorm.includes(q)) score += 14
  if (entry.geoNorm.includes(q)) score += 12
  if (entry.hostNorm.includes(q)) score += 10
  return score
}

export interface DuplicateCandidateSource {
  id: string
  code: string
  name: string
  originalTitle: string | null
  alternateTitles: string[]
  acronym: string | null
  publisherId: string
  publisherUnknown?: boolean
  externalIds: string[]
  locators: string[]
  indicators?: string[]
  geoAreas?: string[]
}

export interface DuplicateHintItem {
  sourceId: string
  code: string
  title: string
  reason: string
}

export function findSourceDuplicateHints(
  existing: DuplicateCandidateSource[],
  candidate: {
    title?: string | null
    originalTitle?: string | null
    acronym?: string | null
    publisherId?: string | null
    locator?: string | null
    externalId?: string | null
    excludeSourceId?: string | null
  },
): DuplicateHintItem[] {
  const titleNorm = normalizeSearchText(candidate.title ?? '')
  const origNorm = normalizeSearchText(candidate.originalTitle ?? '')
  const acronymNorm = normalizeSearchText(candidate.acronym ?? '')
  const locNorm = normalizeLocatorForComparison(candidate.locator)
  const extNorm = normalizeSearchText(candidate.externalId ?? '')

  const hints: DuplicateHintItem[] = []
  for (const row of existing) {
    if (candidate.excludeSourceId && row.id === candidate.excludeSourceId) continue
    const rTitle = normalizeSearchText(row.name)
    const rOrig = normalizeSearchText(row.originalTitle ?? '')
    const rAcronym = normalizeSearchText(row.acronym ?? '')
    const rAlts = row.alternateTitles.map((a) => normalizeSearchText(a))
    const reasons: string[] = []

    if (titleNorm && (rTitle === titleNorm || rOrig === titleNorm || rAlts.includes(titleNorm))) {
      reasons.push('عنوان هم‌نام یا عنوان جایگزین مشابه')
    } else if (titleNorm.length >= 6 && (rTitle.includes(titleNorm) || titleNorm.includes(rTitle))) {
      reasons.push('شباهت بالا در عنوان')
    }
    if (origNorm && (rOrig === origNorm || rTitle === origNorm)) {
      reasons.push('نام اصلی یکسان')
    }
    if (acronymNorm && acronymNorm.length >= 2 && rAcronym === acronymNorm) {
      reasons.push('سرواژه (Acronym) یکسان')
    }
    if (locNorm && row.locators.some((l) => normalizeLocatorForComparison(l) === locNorm)) {
      reasons.push('نشانی عمومی مشابه')
    }
    if (extNorm && row.externalIds.some((e) => normalizeSearchText(e) === extNorm)) {
      reasons.push('شناسه خارجی یکسان')
    }
    if (reasons.length > 0) {
      hints.push({
        sourceId: row.id,
        code: row.code,
        title: row.name,
        reason: reasons.join(' · '),
      })
    }
  }
  return hints.slice(0, 6)
}

export interface BlockedDuplicateCandidate {
  sourceAId: string
  sourceBId: string
  reasons: string[]
  /** No misleading similarity percentage! Just explainable deterministic signals. */
  signalCount: number
}

/**
 * Non-O(n²) blocked duplicate candidate discovery (FP-06.11):
 * Groups sources by deterministic blocking keys (normalized locator, external ID,
 * exact acronym, normalized title prefix token) so large registries never do unrestricted pairwise scans.
 * Never flags pairs solely on shared hostname, publisher, country, or subject.
 */
export function generateDuplicateCandidatesIndexed(
  sources: DuplicateCandidateSource[],
  maxPairs = 60,
  maxBucketSize = 25,
): BlockedDuplicateCandidate[] {
  const buckets = new Map<string, DuplicateCandidateSource[]>()
  const addToBucket = (key: string, row: DuplicateCandidateSource) => {
    if (!key) return
    const list = buckets.get(key)
    if (list) list.push(row)
    else buckets.set(key, [row])
  }

  for (const s of sources) {
    for (const loc of s.locators) {
      const nl = normalizeLocatorForComparison(loc)
      if (nl && nl.includes('/')) addToBucket(`loc:${nl}`, s)
    }
    for (const ext of s.externalIds) {
      const ne = normalizeSearchText(ext)
      if (ne.length >= 3) addToBucket(`ext:${ne}`, s)
    }
    const acr = normalizeSearchText(s.acronym ?? '')
    if (acr.length >= 2) addToBucket(`acr:${acr}`, s)
    const tNorm = normalizeSearchText(s.name)
    if (tNorm.length >= 5) {
      const firstTwo = tNorm.split(' ').slice(0, 2).join(' ')
      if (firstTwo.length >= 5) addToBucket(`tp:${firstTwo}`, s)
    }
    const oNorm = normalizeSearchText(s.originalTitle ?? '')
    if (oNorm.length >= 5) {
      const firstTwo = oNorm.split(' ').slice(0, 2).join(' ')
      if (firstTwo.length >= 5) addToBucket(`op:${firstTwo}`, s)
    }
  }

  const pairReasons = new Map<string, Set<string>>()
  const record = (a: string, b: string, reason: string) => {
    const [x, y] = a < b ? [a, b] : [b, a]
    const pk = `${x}::${y}`
    let set = pairReasons.get(pk)
    if (!set) {
      set = new Set()
      pairReasons.set(pk, set)
    }
    set.add(reason)
  }

  for (const [key, list] of buckets.entries()) {
    if (list.length < 2 || list.length > maxBucketSize) continue
    const reason = key.startsWith('loc:')
      ? 'نشانی دسترسی عمومی یکسان'
      : key.startsWith('ext:')
        ? 'شناسه بیرونی مشترک'
        : key.startsWith('acr:')
          ? 'سرواژه (Acronym) یکسان'
          : key.startsWith('tp:')
            ? 'پیشوند عنوان فارسی مشابه'
            : 'پیشوند عنوان اصلی مشابه'
    for (let i = 0; i < list.length; i += 1) {
      for (let j = i + 1; j < list.length; j += 1) {
        if (list[i].id === list[j].id) continue
        record(list[i].id, list[j].id, reason)
      }
    }
  }

  const out: BlockedDuplicateCandidate[] = []
  for (const [pk, reasons] of pairReasons.entries()) {
    const [sourceAId, sourceBId] = pk.split('::')
    out.push({
      sourceAId,
      sourceBId,
      reasons: [...reasons],
      signalCount: reasons.size,
    })
  }
  return out.sort((a, b) => b.signalCount - a.signalCount || a.sourceAId.localeCompare(b.sourceAId)).slice(0, maxPairs)
}
