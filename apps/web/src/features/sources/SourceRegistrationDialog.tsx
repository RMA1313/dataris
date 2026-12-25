import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronUp, Plus, AlertTriangle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { Dialog } from '../../shared/ui/Dialog'
import { Button } from '../../shared/ui/Button'
import type { PrimaryModality, SourceType } from '../../preview/domain/types'
import type {
  SourceAccessMethodType,
  SourceAuthRequirement,
  TemporalPrecision,
} from '../../preview/domain/sourceAtlasTypes'
import {
  createPlatform,
  createPublisher,
  fetchDuplicateHints,
  invalidateSourceAtlasQueries,
  registerSource,
  type SourceDuplicateHintDTO,
} from './source-atlas-api'
import {
  ACCESS_METHOD_LABELS,
  AUTH_LABELS,
  DUPLICATE_REASON_LABELS,
  MODALITY_LABELS,
  SOURCE_TYPE_LABELS,
  atlasLabel,
} from './sourceAtlasLabels'

export interface SourceRegistrationDialogProps {
  open: boolean
  onClose: () => void
  onCreated?: (sourceId: string) => void
  publishers: Array<{ id: string; name: string }>
  platforms: Array<{ id: string; name: string }>
  users: Array<{ id: string; name: string }>
}

export function SourceRegistrationDialog({
  open,
  onClose,
  onCreated,
  publishers,
  platforms,
  users,
}: SourceRegistrationDialogProps) {
  const { i18n } = useTranslation()
  const lang = i18n.language
  const isEn = lang.startsWith('en')
  const queryClient = useQueryClient()

  // Core Quick Capture fields
  const [title, setTitle] = useState('')
  const [url, setUrl] = useState('')
  const [publisherId, setPublisherId] = useState('')
  const [note, setNote] = useState('')

  // Progressive disclosure detailed fields
  const [showDetailed, setShowDetailed] = useState(false)
  const [originalTitle, setOriginalTitle] = useState('')
  const [acronym, setAcronym] = useState('')
  const [description, setDescription] = useState('')
  const [sourceType, setSourceType] = useState<SourceType>('data_portal')
  const [platformId, setPlatformId] = useState('')
  const [subjectsRaw, setSubjectsRaw] = useState('')
  const [keywordsRaw, setKeywordsRaw] = useState('')
  const [modality, setModality] = useState<PrimaryModality>('tabular')
  const [geoAreasRaw, setGeoAreasRaw] = useState('')
  const [geoGranularity, setGeoGranularity] = useState('')
  const [frequency, setFrequency] = useState('')
  const [startRaw, setStartRaw] = useState('')
  const [endRaw, setEndRaw] = useState('')
  const [precision, setPrecision] = useState<TemporalPrecision>('year')
  const [knownGapLabel, setKnownGapLabel] = useState('')
  const [accessMethodType, setAccessMethodType] = useState<SourceAccessMethodType>('web_page')
  const [authRequirement, setAuthRequirement] = useState<SourceAuthRequirement>('unknown')
  const [format, setFormat] = useState('')
  const [responsibleUserId, setResponsibleUserId] = useState('')
  const [fieldNamesRaw, setFieldNamesRaw] = useState('')
  const [internalRestricted, setInternalRestricted] = useState(false)

  // Inline provisional publisher & platform creation preserving form draft
  const [addedPublishers, setAddedPublishers] = useState<Array<{ id: string; name: string }>>([])
  const [addedPlatforms, setAddedPlatforms] = useState<Array<{ id: string; name: string }>>([])
  const localPublishers = useMemo(() => {
    const seen = new Set<string>()
    return [...addedPublishers, ...publishers].filter((p) => {
      if (seen.has(p.id)) return false
      seen.add(p.id)
      return true
    })
  }, [addedPublishers, publishers])
  const localPlatforms = useMemo(() => {
    const seen = new Set<string>()
    return [...addedPlatforms, ...platforms].filter((pl) => {
      if (seen.has(pl.id)) return false
      seen.add(pl.id)
      return true
    })
  }, [addedPlatforms, platforms])
  const [addingPublisher, setAddingPublisher] = useState(false)
  const [newPubName, setNewPubName] = useState('')
  const [addingPlatform, setAddingPlatform] = useState(false)
  const [newPlatName, setNewPlatName] = useState('')

  // Duplicate hints & guard
  const [hints, setHints] = useState<SourceDuplicateHintDTO[]>([])
  const [errorMsg, setErrorMsg] = useState<string | null>(null)
  const [confirmDiscard, setConfirmDiscard] = useState(false)

  const isDirty = Boolean(
    title.trim() || url.trim() || note.trim() || originalTitle.trim() || description.trim(),
  )

  useEffect(() => {
    if (!open) return
    const qTooShort = title.trim().length < 3 && url.trim().length < 8
    const timer = window.setTimeout(() => {
      if (qTooShort) {
        setHints([])
        return
      }
      void fetchDuplicateHints({
        title: title.trim() || undefined,
        originalTitle: originalTitle.trim() || undefined,
        acronym: acronym.trim() || undefined,
        publisherId: publisherId || null,
        locator: url.trim() || undefined,
      })
        .then((res) => setHints(res.hints))
        .catch(() => setHints([]))
    }, qTooShort ? 0 : 260)
    return () => window.clearTimeout(timer)
  }, [open, title, url, originalTitle, acronym, publisherId])

  const resetForm = () => {
    setTitle('')
    setUrl('')
    setPublisherId('')
    setNote('')
    setShowDetailed(false)
    setOriginalTitle('')
    setAcronym('')
    setDescription('')
    setSourceType('data_portal')
    setPlatformId('')
    setSubjectsRaw('')
    setKeywordsRaw('')
    setModality('tabular')
    setGeoAreasRaw('')
    setGeoGranularity('')
    setFrequency('')
    setStartRaw('')
    setEndRaw('')
    setPrecision('year')
    setKnownGapLabel('')
    setAccessMethodType('web_page')
    setAuthRequirement('unknown')
    setFormat('')
    setResponsibleUserId('')
    setFieldNamesRaw('')
    setInternalRestricted(false)
    setAddingPublisher(false)
    setNewPubName('')
    setAddingPlatform(false)
    setNewPlatName('')
    setHints([])
    setErrorMsg(null)
    setConfirmDiscard(false)
  }

  const handleRequestClose = () => {
    if (isDirty && !confirmDiscard) {
      setConfirmDiscard(true)
      return
    }
    resetForm()
    onClose()
  }

  const inlinePubMutation = useMutation({
    mutationFn: (name: string) =>
      createPublisher({ name, isProvisional: true, sector: 'نامشخص' }),
    onSuccess: (created) => {
      setAddedPublishers((prev) => [{ id: created.id, name: created.name }, ...prev])
      setPublisherId(created.id)
      setNewPubName('')
      setAddingPublisher(false)
      invalidateSourceAtlasQueries(queryClient)
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const inlinePlatMutation = useMutation({
    mutationFn: (name: string) =>
      createPlatform({
        name,
        platformType: 'open_data_portal',
        publisherIds: publisherId ? [publisherId] : [],
      }),
    onSuccess: (created) => {
      setAddedPlatforms((prev) => [{ id: created.id, name: created.name }, ...prev])
      setPlatformId(created.id)
      setNewPlatName('')
      setAddingPlatform(false)
      invalidateSourceAtlasQueries(queryClient)
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const submitMutation = useMutation({
    mutationFn: () => {
      const splitComma = (raw: string) =>
        raw
          .split(/[,،]/)
          .map((x) => x.trim())
          .filter(Boolean)
      const intervals =
        startRaw.trim()
          ? [
              {
                id: `iv-${Date.now()}`,
                label: endRaw.trim() ? `${startRaw.trim()} تا ${endRaw.trim()}` : `${startRaw.trim()} تاکنون`,
                startRaw: startRaw.trim(),
                endRaw: endRaw.trim() || null,
                startNorm: startRaw.trim(),
                endNorm: endRaw.trim() || null,
                precision,
                isOpenEnded: !endRaw.trim(),
                calendar: (startRaw.trim().startsWith('13') || startRaw.trim().startsWith('14') ? 'jalali' : 'gregorian') as 'jalali' | 'gregorian',
                notes: null,
              },
            ]
          : []
      const declaredFields = splitComma(fieldNamesRaw).map((name) => ({
        collectionName: null,
        originalName: name,
        persianLabel: name,
        description: '',
        dataType: 'declared',
        unit: null,
        classificationSystem: null,
        syntheticExample: null,
        nullable: null,
        relatedVariable: null,
      }))
      return registerSource({
        title: title.trim() || undefined,
        url: url.trim() || undefined,
        publisherId: publisherId || null,
        platformIds: platformId ? [platformId] : [],
        originalTitle: originalTitle.trim() || undefined,
        acronym: acronym.trim() || undefined,
        description: description.trim() || undefined,
        sourceType,
        subjects: splitComma(subjectsRaw),
        keywords: splitComma(keywordsRaw),
        modalities: [modality],
        geoAreas: splitComma(geoAreasRaw),
        geoGranularity: geoGranularity.trim() || undefined,
        frequency: frequency.trim() || undefined,
        intervals,
        knownGapLabel: knownGapLabel.trim() || undefined,
        declaredFields,
        accessMethodType,
        authRequirement,
        format: format.trim() || undefined,
        responsibleUserId: responsibleUserId || null,
        note: note.trim() || undefined,
        internalRestricted,
      })
    },
    onSuccess: (res) => {
      invalidateSourceAtlasQueries(queryClient)
      const createdId = res.source.id
      resetForm()
      onClose()
      onCreated?.(createdId)
    },
    onError: (err: Error) => {
      setErrorMsg(err.message)
    },
  })

  return (
    <Dialog
      open={open}
      onClose={handleRequestClose}
      busy={submitMutation.isPending}
      title={isEn ? 'Register data source' : 'ثبت منبع داده جدید'}
      description={
        isEn
          ? 'Enter a title or a public URL to capture quickly. Complete remaining metadata later.'
          : 'برای ثبت سریع، تنها عنوان یا نشانی عمومی کافی است؛ سایر فراداده‌ها را می‌توانید بعداً تکمیل کنید.'
      }
      className="max-w-2xl"
    >
      <div className="sa-page" style={{ gap: '0.85rem' }}>
        {confirmDiscard && (
          <div className="sa-hint-box" role="alert">
            <span>
              {isEn
                ? 'You have unsaved entries. Discard this draft?'
                : 'اطلاعات واردشده هنوز ذخیره نشده‌اند. پیش‌نویس حذف شود؟'}
            </span>
            <div className="sa-toolbar-group">
              <Button size="sm" variant="destructive" onClick={() => { resetForm(); onClose() }}>
                {isEn ? 'Discard' : 'حذف پیش‌نویس'}
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setConfirmDiscard(false)}>
                {isEn ? 'Keep editing' : 'ادامه ویرایش'}
              </Button>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="sa-error-box" role="alert">
            {errorMsg}
          </div>
        )}

        {/* Quick Capture */}
        <div className="sa-form-grid">
          <div className="sa-field sa-form-col-full">
            <label htmlFor="sa-reg-title">{isEn ? 'Source title' : 'عنوان منبع (یا از نشانی استخراج می‌شود)'}</label>
            <input
              id="sa-reg-title"
              className="sa-input"
              value={title}
              onChange={(e) => { setTitle(e.target.value); setErrorMsg(null) }}
              placeholder={isEn ? 'e.g. National Energy Balance Archive' : 'مثال: ترازنامه انرژی ملی یا نام اولیه منبع'}
            />
          </div>
          <div className="sa-field sa-form-col-full">
            <label htmlFor="sa-reg-url">{isEn ? 'Public URL (http/https)' : 'نشانی اینترنتی عمومی (http/https)'}</label>
            <input
              id="sa-reg-url"
              className="sa-input"
              dir="ltr"
              value={url}
              onChange={(e) => { setUrl(e.target.value); setErrorMsg(null) }}
              placeholder="https://example.org/dataset"
            />
          </div>

          <div className="sa-field">
            <label htmlFor="sa-reg-pub">{isEn ? 'Publisher (optional)' : 'ناشر (اختیاری)'}</label>
            <div style={{ display: 'flex', gap: '0.35rem' }}>
              <select
                id="sa-reg-pub"
                className="sa-select"
                style={{ flex: 1 }}
                value={publisherId}
                onChange={(e) => setPublisherId(e.target.value)}
              >
                <option value="">{isEn ? 'Unknown / decide later' : 'نامشخص / تعیین در آینده'}</option>
                {localPublishers.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                aria-label={isEn ? 'Add provisional publisher' : 'افزودن ناشر جدید'}
                onClick={() => setAddingPublisher((v) => !v)}
              >
                <Plus size={14} />
              </Button>
            </div>
            {addingPublisher && (
              <div style={{ display: 'flex', gap: '0.35rem', marginBlockStart: '0.35rem' }}>
                <input
                  className="sa-input"
                  style={{ flex: 1 }}
                  value={newPubName}
                  onChange={(e) => setNewPubName(e.target.value)}
                  placeholder={isEn ? 'New publisher name' : 'نام ناشر موقت'}
                />
                <Button
                  type="button"
                  size="sm"
                  disabled={!newPubName.trim() || inlinePubMutation.isPending}
                  onClick={() => inlinePubMutation.mutate(newPubName.trim())}
                >
                  {isEn ? 'Add' : 'ثبت'}
                </Button>
              </div>
            )}
          </div>

          <div className="sa-field">
            <label htmlFor="sa-reg-plat">{isEn ? 'Publishing platform (optional)' : 'بستر انتشار (اختیاری)'}</label>
            <div style={{ display: 'flex', gap: '0.35rem' }}>
              <select
                id="sa-reg-plat"
                className="sa-select"
                style={{ flex: 1 }}
                value={platformId}
                onChange={(e) => setPlatformId(e.target.value)}
              >
                <option value="">{isEn ? 'None / unspecified' : 'انتخاب‌نشده'}</option>
                {localPlatforms.map((pl) => (
                  <option key={pl.id} value={pl.id}>{pl.name}</option>
                ))}
              </select>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                aria-label={isEn ? 'Add platform' : 'افزودن بستر انتشار'}
                onClick={() => setAddingPlatform((v) => !v)}
              >
                <Plus size={14} />
              </Button>
            </div>
            {addingPlatform && (
              <div style={{ display: 'flex', gap: '0.35rem', marginBlockStart: '0.35rem' }}>
                <input
                  className="sa-input"
                  style={{ flex: 1 }}
                  value={newPlatName}
                  onChange={(e) => setNewPlatName(e.target.value)}
                  placeholder={isEn ? 'New platform name' : 'نام بستر انتشار'}
                />
                <Button
                  type="button"
                  size="sm"
                  disabled={!newPlatName.trim() || inlinePlatMutation.isPending}
                  onClick={() => inlinePlatMutation.mutate(newPlatName.trim())}
                >
                  {isEn ? 'Add' : 'ثبت'}
                </Button>
              </div>
            )}
          </div>

          <div className="sa-field sa-form-col-full">
            <label htmlFor="sa-reg-note">{isEn ? 'Research note (optional)' : 'یادداشت پژوهشی اولیه (اختیاری)'}</label>
            <textarea
              id="sa-reg-note"
              className="sa-textarea"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder={isEn ? 'Why was this source identified? Any caveat?' : 'علت شناسایی این منبع یا نکات مهم بررسی بعدی…'}
            />
          </div>
        </div>

        {/* Non-blocking duplicate hints */}
        {hints.length > 0 && (
          <div className="sa-hint-box" role="status">
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 600 }}>
              <AlertTriangle size={15} />
              <span>
                {isEn
                  ? 'Possible matching sources found (no auto-merge):'
                  : 'منابع مشابه احتمالی یافت شدند (بدون ادغام خودکار):'}
              </span>
            </div>
            {hints.map((h) => (
              <div key={h.sourceId} style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem' }}>
                <Link
                  to={`/sources/${encodeURIComponent(h.sourceId)}`}
                  style={{ color: 'var(--accent)', textDecoration: 'underline' }}
                >
                  {h.name} ({h.code})
                </Link>
                <span style={{ color: 'var(--ink-secondary)', fontSize: '0.75rem' }}>
                  {atlasLabel(DUPLICATE_REASON_LABELS, h.reason, lang)}
                </span>
              </div>
            ))}
          </div>
        )}

        {/* Progressive disclosure for detailed metadata */}
        <button
          type="button"
          className="sa-disclosure-btn"
          aria-expanded={showDetailed}
          onClick={() => setShowDetailed((v) => !v)}
        >
          <span>{isEn ? 'Detailed metadata (optional)' : 'تکمیل فراداده تکمیلی (موضوع، پوشش، دسترسی و فیلدها)'}</span>
          {showDetailed ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
        </button>

        {showDetailed && (
          <div className="sa-form-grid">
            <div className="sa-field">
              <label htmlFor="sa-reg-orig">{isEn ? 'Original title' : 'عنوان زبان اصلی'}</label>
              <input id="sa-reg-orig" className="sa-input" value={originalTitle} onChange={(e) => setOriginalTitle(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-acr">{isEn ? 'Acronym' : 'نام اختصاری'}</label>
              <input id="sa-reg-acr" className="sa-input" dir="ltr" value={acronym} onChange={(e) => setAcronym(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-type">{isEn ? 'Source type' : 'نوع منبع'}</label>
              <select id="sa-reg-type" className="sa-select" value={sourceType} onChange={(e) => setSourceType(e.target.value as SourceType)}>
                {Object.keys(SOURCE_TYPE_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(SOURCE_TYPE_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-mod">{isEn ? 'Primary modality' : 'نوع داده'}</label>
              <select id="sa-reg-mod" className="sa-select" value={modality} onChange={(e) => setModality(e.target.value as PrimaryModality)}>
                {Object.keys(MODALITY_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(MODALITY_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-sub">{isEn ? 'Subjects (comma-separated)' : 'موضوعات (با ویرگول جدا کنید)'}</label>
              <input id="sa-reg-sub" className="sa-input" value={subjectsRaw} onChange={(e) => setSubjectsRaw(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-kw">{isEn ? 'Keywords' : 'کلیدواژه‌ها'}</label>
              <input id="sa-reg-kw" className="sa-input" value={keywordsRaw} onChange={(e) => setKeywordsRaw(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-geo">{isEn ? 'Geographic areas' : 'مناطق جغرافیایی'}</label>
              <input id="sa-reg-geo" className="sa-input" value={geoAreasRaw} onChange={(e) => setGeoAreasRaw(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-gran">{isEn ? 'Granularity' : 'دقت جغرافیایی'}</label>
              <input id="sa-reg-gran" className="sa-input" value={geoGranularity} onChange={(e) => setGeoGranularity(e.target.value)} placeholder={isEn ? 'Country, Province...' : 'کشوری، استانی...'} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-freq">{isEn ? 'Update cadence' : 'تواتر انتشار'}</label>
              <input id="sa-reg-freq" className="sa-input" value={frequency} onChange={(e) => setFrequency(e.target.value)} placeholder={isEn ? 'Annual, Monthly...' : 'سالانه، ماهانه...'} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-prec">{isEn ? 'Temporal precision' : 'دقت زمانی'}</label>
              <select id="sa-reg-prec" className="sa-select" value={precision} onChange={(e) => setPrecision(e.target.value as TemporalPrecision)}>
                <option value="year">{isEn ? 'Year' : 'سال'}</option>
                <option value="month">{isEn ? 'Month' : 'ماه'}</option>
                <option value="day">{isEn ? 'Day' : 'روز'}</option>
                <option value="quarter">{isEn ? 'Quarter' : 'فصل'}</option>
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-start">{isEn ? 'Start (e.g. 2015)' : 'شروع پوشش (مثال: 1395 یا 2015)'}</label>
              <input id="sa-reg-start" className="sa-input" dir="ltr" value={startRaw} onChange={(e) => setStartRaw(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-end">{isEn ? 'End (empty = open)' : 'پایان (خالی = تاکنون)'}</label>
              <input id="sa-reg-end" className="sa-input" dir="ltr" value={endRaw} onChange={(e) => setEndRaw(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-reg-gap">{isEn ? 'Known historical gap (optional)' : 'وقفه تاریخی شناخته‌شده (اختیاری)'}</label>
              <input id="sa-reg-gap" className="sa-input" value={knownGapLabel} onChange={(e) => setKnownGapLabel(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-am">{isEn ? 'Access method' : 'روش دسترسی'}</label>
              <select id="sa-reg-am" className="sa-select" value={accessMethodType} onChange={(e) => setAccessMethodType(e.target.value as SourceAccessMethodType)}>
                {Object.keys(ACCESS_METHOD_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(ACCESS_METHOD_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-auth">{isEn ? 'Auth requirement' : 'نیاز به احراز هویت'}</label>
              <select id="sa-reg-auth" className="sa-select" value={authRequirement} onChange={(e) => setAuthRequirement(e.target.value as SourceAuthRequirement)}>
                {Object.keys(AUTH_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(AUTH_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-fmt">{isEn ? 'Format' : 'قالب فایل/خروجی'}</label>
              <input id="sa-reg-fmt" className="sa-input" dir="ltr" value={format} onChange={(e) => setFormat(e.target.value)} placeholder="CSV, JSON, GeoTIFF..." />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-reg-owner">{isEn ? 'Researcher' : 'مسئول بررسی'}</label>
              <select id="sa-reg-owner" className="sa-select" value={responsibleUserId} onChange={(e) => setResponsibleUserId(e.target.value)}>
                <option value="">{isEn ? 'Current user' : 'کاربر فعلی'}</option>
                {users.map((u) => (
                  <option key={u.id} value={u.id}>{u.name}</option>
                ))}
              </select>
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-reg-fields">{isEn ? 'Declared fields / indicators (comma-separated)' : 'فیلدها یا شاخص‌های اعلام‌شده (با ویرگول جدا کنید)'}</label>
              <input id="sa-reg-fields" className="sa-input" value={fieldNamesRaw} onChange={(e) => setFieldNamesRaw(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-reg-desc">{isEn ? 'Description' : 'توضیحات'}</label>
              <textarea id="sa-reg-desc" className="sa-textarea" value={description} onChange={(e) => setDescription(e.target.value)} />
            </div>
            <label className="sa-field sa-form-col-full" style={{ flexDirection: 'row', alignItems: 'center', gap: '0.45rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={internalRestricted}
                onChange={(e) => setInternalRestricted(e.target.checked)}
              />
              <span>{isEn ? 'Mark as internal restricted source' : 'منبع دارای محدودیت دسترسی داخلی'}</span>
            </label>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem', paddingBlockStart: '0.4rem', borderBlockStart: '1px solid var(--border)' }}>
          <Button variant="secondary" onClick={handleRequestClose} disabled={submitMutation.isPending}>
            {isEn ? 'Cancel' : 'انصراف'}
          </Button>
          <Button
            onClick={() => submitMutation.mutate()}
            disabled={submitMutation.isPending || (!title.trim() && !url.trim())}
          >
            {submitMutation.isPending
              ? (isEn ? 'Saving…' : 'در حال ثبت…')
              : (isEn ? 'Register source' : 'ثبت در اطلس منابع')}
          </Button>
        </div>
      </div>
    </Dialog>
  )
}
