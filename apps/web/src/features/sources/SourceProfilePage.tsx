import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Archive,
  CheckCircle2,
  ClipboardCopy,
  ExternalLink,
  Link2,
  Lock,
  Plus,
  Star,
  Trash2,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SectionTabs } from '../../shared/ui/SectionTabs'
import { Button } from '../../shared/ui/Button'
import { Dialog } from '../../shared/ui/Dialog'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { safeExternalUrl } from '../../shared/security/url'
import { isPreviewMode } from '../../shared/runtime'
import { CollaborationThread } from '../personal/CollaborationThread'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import { SourceAssessmentsPanel } from './SourceAssessmentsPanel'
import { SourcePublicationsPanel } from './SourcePublicationsPanel'
import { SourceRelationshipsPanel } from './SourceRelationshipsPanel'
import type { SourceAccessMethodType, SourceAuthRequirement } from '../../preview/domain/sourceAtlasTypes'
import {
  addAccessMethod,
  createSourceInvestigationTask,
  deleteAccessMethod,
  fetchSourceProfile,
  invalidateSourceAtlasQueries,
  IS_SOURCE_PREVIEW_BUILD,
  linkSourceToProject,
  setPreferredAccessMethod,
  sourceAtlasQueryKey,
  updateCollectionItems,
  updateSource,
} from './source-atlas-api'
import {
  ACCESS_METHOD_LABELS,
  ACCESSIBILITY_LABELS,
  ACQUISITION_DERIVED_LABELS,
  AUTH_LABELS,
  GEO_LEVEL_LABELS,
  LIFECYCLE_STATUS_LABELS,
  MODALITY_LABELS,
  PLATFORM_TYPE_LABELS,
  PUBLISHER_ROLE_LABELS,
  RESEARCH_STATUS_LABELS,
  REUSE_STATUS_LABELS,
  SOURCE_TYPE_LABELS,
  atlasLabel,
} from './sourceAtlasLabels'
import { PublisherMonogram } from './SourceIdentityMarks'
import './sourceAtlas.css'

type ProfileTab = 'overview' | 'coverage' | 'access' | 'linked' | 'notes' | 'history'

export function SourceProfilePage() {
  if (!IS_SOURCE_PREVIEW_BUILD || !isPreviewMode()) {
    return (
      <PageContainer family="detail">
        <EmptyPlate
          title="پرونده منبع در این حالت در دسترس نیست"
          description="اطلس پیشرفته منابع در حال حاضر در حالت پیش‌نمایش فعال است."
        />
      </PageContainer>
    )
  }
  return <PreviewSourceProfile />
}

function PreviewSourceProfile() {
  const { sourceId = '' } = useParams()
  const navigate = useNavigate()
  const { i18n } = useTranslation()
  const lang = i18n.language
  const isEn = lang.startsWith('en')
  const queryClient = useQueryClient()

  const [tab, setTab] = useState<ProfileTab>('overview')
  const [notice, setNotice] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // Add access method dialog
  const [amOpen, setAmOpen] = useState(false)
  const [amName, setAmName] = useState('')
  const [amType, setAmType] = useState<SourceAccessMethodType>('rest_api')
  const [amUrl, setAmUrl] = useState('')
  const [amFormat, setAmFormat] = useState('')
  const [amAuth, setAmAuth] = useState<SourceAuthRequirement>('none')
  const [amNotes, setAmNotes] = useState('')
  const [amPref, setAmPref] = useState(false)

  // Link project & investigation task dialogs
  const [linkProjOpen, setLinkProjOpen] = useState(false)
  const [selectedProjId, setSelectedProjId] = useState('')
  const [taskOpen, setTaskOpen] = useState(false)
  const [taskProjId, setTaskProjId] = useState('')
  const [taskTitle, setTaskTitle] = useState('')
  const [taskAssigneeId, setTaskAssigneeId] = useState('')
  const [taskDueAt, setTaskDueAt] = useState('')

  const profileQuery = useQuery({
    queryKey: sourceAtlasQueryKey('profile', sourceId),
    queryFn: () => fetchSourceProfile(sourceId),
    enabled: Boolean(sourceId),
    staleTime: 0,
  })

  const refresh = (msg?: string) => {
    invalidateSourceAtlasQueries(queryClient)
    setErrorMsg(null)
    if (msg) setNotice(msg)
  }

  const updateMut = useMutation({
    mutationFn: (patch: Record<string, unknown>) => updateSource(sourceId, patch),
    onSuccess: () => refresh(isEn ? 'Source updated.' : 'تغییرات منبع ذخیره شد.'),
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const addAmMut = useMutation({
    mutationFn: () =>
      addAccessMethod(sourceId, {
        displayName: amName.trim(),
        methodType: amType,
        publicLocator: amUrl.trim() || undefined,
        format: amFormat.trim() || undefined,
        authRequirement: amAuth,
        notes: amNotes.trim() || undefined,
        isPreferred: amPref,
      }),
    onSuccess: () => {
      setAmOpen(false)
      setAmName('')
      setAmUrl('')
      setAmFormat('')
      setAmNotes('')
      setAmPref(false)
      refresh(isEn ? 'Access method added.' : 'روش دسترسی جدید ثبت شد.')
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const preferAmMut = useMutation({
    mutationFn: (methodId: string) => setPreferredAccessMethod(sourceId, methodId),
    onSuccess: () => refresh(isEn ? 'Preferred method updated.' : 'روش دسترسی ترجیحی تغییر کرد.'),
  })

  const deleteAmMut = useMutation({
    mutationFn: (methodId: string) => deleteAccessMethod(sourceId, methodId),
    onSuccess: () => refresh(isEn ? 'Access method removed.' : 'روش دسترسی حذف شد.'),
  })

  const linkProjMut = useMutation({
    mutationFn: () => linkSourceToProject(sourceId, selectedProjId),
    onSuccess: () => {
      setLinkProjOpen(false)
      setSelectedProjId('')
      refresh(isEn ? 'Linked to project.' : 'منبع به پروژه مرتبط شد.')
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const createTaskMut = useMutation({
    mutationFn: () =>
      createSourceInvestigationTask(sourceId, {
        projectId: taskProjId,
        title: taskTitle.trim(),
        assigneeId: taskAssigneeId || undefined,
        dueAt: taskDueAt || undefined,
      }),
    onSuccess: () => {
      setTaskOpen(false)
      setTaskTitle('')
      setTaskDueAt('')
      refresh(
        isEn
          ? 'Investigation task created in the project and assigned.'
          : 'فعالیت بررسی ایجاد شد و در کارتابل پروژه و فضای شخصی مسئول قرار گرفت.',
      )
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const addToColMut = useMutation({
    mutationFn: (colId: string) => updateCollectionItems(colId, [sourceId], 'add'),
    onSuccess: () => refresh(isEn ? 'Added to collection.' : 'به مجموعه افزوده شد.'),
  })

  const copyLocator = async (val: string) => {
    try {
      await navigator.clipboard.writeText(val)
      setNotice(isEn ? 'Sanitized locator copied.' : 'نشانی امن در حافظه کپی شد.')
    } catch {
      setErrorMsg(isEn ? 'Clipboard copy failed.' : 'کپی در حافظه انجام نشد.')
    }
  }

  if (profileQuery.isLoading) {
    return (
      <PageContainer family="detail">
        <LoadingPlates count={4} />
      </PageContainer>
    )
  }

  if (profileQuery.isError || !profileQuery.data) {
    return (
      <PageContainer family="detail">
        <ErrorNotice
          message={
            profileQuery.error instanceof Error
              ? profileQuery.error.message
              : isEn
                ? 'Source not accessible.'
                : 'منبع مورد نظر در دسترس نیست.'
          }
          onRetry={() => navigate('/sources')}
        />
      </PageContainer>
    )
  }

  const profile = profileQuery.data
  const meta = profile.meta
  const safeMainUrl = safeExternalUrl(profile.endpointUrl)

  return (
    <PageContainer family="detail">
      <div className="sa-page">
        <PageHeader
          breadcrumbs={[
            { label: isEn ? 'Source Atlas' : 'اطلس منابع', to: '/sources' },
            { label: profile.name },
          ]}
          mark={
            <PublisherMonogram
              seed={profile.publisher?.id ?? profile.id}
              name={profile.publisher?.name ?? profile.name}
              acronym={meta?.acronym}
              unknown={profile.publisherUnknown}
              size="lg"
            />
          }
          eyebrow={
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.5rem' }}>
              <span>{profile.code}</span>
              {meta?.acronym && <span dir="ltr">· {meta.acronym}</span>}
              {meta?.internalRestricted && (
                <span className="sa-status-tag is-restricted">
                  <Lock size={11} />
                  {isEn ? 'Restricted' : 'محدود داخلی'}
                </span>
              )}
            </span>
          }
          title={profile.name}
          description={
            meta?.originalTitle && meta.originalTitle !== profile.name ? (
              <span dir="auto">{meta.originalTitle}</span>
            ) : undefined
          }
          actions={
            profile.canEdit ? (
              <div className="sa-toolbar-group">
                <Button variant="secondary" size="sm" onClick={() => setTaskOpen(true)}>
                  <Plus size={14} />
                  <span>{isEn ? 'Investigation task' : 'ایجاد فعالیت بررسی'}</span>
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={updateMut.isPending}
                  onClick={() => updateMut.mutate({ markVerified: true, researchStatus: 'assessed' })}
                >
                  <CheckCircle2 size={14} />
                  <span>{isEn ? 'Mark verified' : 'تأیید بازبینی'}</span>
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={updateMut.isPending}
                  onClick={() =>
                    updateMut.mutate({
                      lifecycleStatus: meta?.lifecycleStatus === 'archived' ? 'active' : 'archived',
                    })
                  }
                >
                  <Archive size={14} />
                  <span>
                    {meta?.lifecycleStatus === 'archived'
                      ? (isEn ? 'Restore' : 'بازیابی')
                      : (isEn ? 'Archive' : 'بایگانی')}
                  </span>
                </Button>
                <Link
                  to={`/sources/compare?ids=${encodeURIComponent(profile.id)}`}
                  className="sa-subnav-link"
                  style={{ border: '1px solid var(--border)', background: 'var(--surface)' }}
                >
                  {isEn ? 'Compare' : 'مقایسه'}
                </Link>
              </div>
            ) : (
              <Link
                to={`/sources/compare?ids=${encodeURIComponent(profile.id)}`}
                className="sa-subnav-link"
                style={{ border: '1px solid var(--border)', background: 'var(--surface)' }}
              >
                {isEn ? 'Compare' : 'مقایسه'}
              </Link>
            )
          }
        />

        <SourceAtlasSubNav />

        {notice && (
          <div className="sa-bulk-bar" role="status">
            <span>{notice}</span>
            <Button size="sm" variant="ghost" onClick={() => setNotice(null)}>
              {isEn ? 'Close' : 'بستن'}
            </Button>
          </div>
        )}
        {errorMsg && (
          <div className="sa-error-box" role="alert">
            {errorMsg}
          </div>
        )}

        <SectionTabs<ProfileTab>
          ariaLabel={isEn ? 'Source profile sections' : 'بخش‌های پرونده منبع'}
          activeId={tab}
          onChange={setTab}
          items={[
            { id: 'overview', label: isEn ? 'Overview' : 'معرفی' },
            { id: 'coverage', label: isEn ? 'Content & Coverage' : 'محتوا و پوشش' },
            { id: 'access', label: isEn ? 'Access methods' : 'روش‌های دسترسی', count: profile.accessMethods.length },
            { id: 'linked', label: isEn ? 'Linked data' : 'داده‌های مرتبط', count: profile.linkedAssets.length + profile.linkedProjects.length },
            { id: 'notes', label: isEn ? 'Notes & Reviews' : 'بررسی‌ها و یادداشت‌ها' },
            { id: 'history', label: isEn ? 'History' : 'تاریخچه', count: profile.events.length },
          ]}
        />

        <div className="sa-profile-grid">
          <div className="sa-profile-main">
            {tab === 'overview' && (
              <>
                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Summary & identity' : 'معرفی و هویت منبع'}</h2>
                  <p style={{ margin: 0, fontSize: '0.88rem', lineHeight: 1.7, color: 'var(--ink)' }}>
                    {profile.description || (isEn ? 'No description recorded yet.' : 'هنوز توضیحی برای این منبع ثبت نشده است.')}
                  </p>
                  {meta?.provisionalTitleFromHost && (
                    <div className="sa-hint-box">
                      {isEn
                        ? 'This title was provisionally derived from the URL host and should be refined by a researcher.'
                        : 'این عنوان به‌صورت موقت از دامنه نشانی اینترنتی استخراج شده است و بهتر است توسط پژوهشگر تکمیل شود.'}
                    </div>
                  )}
                  <div className="sa-kv-grid">
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Source type' : 'نوع منبع'}</span>
                      <span className="sa-aside-value">{atlasLabel(SOURCE_TYPE_LABELS, profile.type, lang)}</span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Modalities' : 'گونه‌های داده'}</span>
                      <span className="sa-aside-value">
                        {(meta?.modalities ?? []).map((m) => atlasLabel(MODALITY_LABELS, m, lang)).join('، ') || '—'}
                      </span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Original language' : 'زبان اصلی'}</span>
                      <span className="sa-aside-value">{meta?.originalLanguage ?? '—'}</span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Update cadence' : 'تواتر انتشار'}</span>
                      <span className="sa-aside-value">{meta?.temporalCoverage.frequency || profile.updateCadence}</span>
                    </div>
                  </div>
                  {(meta?.subjects ?? []).length > 0 && (
                    <div className="sa-active-chips">
                      {meta!.subjects.map((sub) => (
                        <span key={sub} className="sa-chip">{sub}</span>
                      ))}
                    </div>
                  )}
                </section>

                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Publishers & Platforms' : 'ناشران و بسترهای انتشار'}</h2>
                  {profile.publisherUnknown ? (
                    <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
                      {isEn
                        ? 'Publisher is currently unknown. You can assign a publisher once verified.'
                        : 'ناشر این منبع هنوز مشخص نشده است. پس از بررسی می‌توانید ناشر یا نقش‌ها را ثبت کنید.'}
                    </p>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.45rem' }}>
                      {profile.publisherRoles.map((r) => (
                        <div key={`${r.publisherId}-${r.role}`} style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.84rem' }}>
                          <Link to="/publishers" style={{ color: 'var(--accent)', fontWeight: 500 }}>
                            {r.publisherName}
                          </Link>
                          <span className="sa-status-tag">{atlasLabel(PUBLISHER_ROLE_LABELS, r.role, lang)}</span>
                        </div>
                      ))}
                    </div>
                  )}
                  {profile.platforms.length > 0 && (
                    <div style={{ paddingBlockStart: '0.5rem', borderBlockStart: '1px solid var(--border)', display: 'flex', flexWrap: 'wrap', gap: '0.45rem' }}>
                      {profile.platforms.map((pl) => (
                        <span key={pl.id} className="sa-chip">
                          {pl.name} · {atlasLabel(PLATFORM_TYPE_LABELS, pl.platformType, lang)}
                        </span>
                      ))}
                    </div>
                  )}
                </section>

                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Methodology & known limitations' : 'روش‌شناسی و محدودیت‌های شناخته‌شده'}</h2>
                  <div className="sa-kv-grid">
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Methodology' : 'روش‌شناسی'}</span>
                      <span className="sa-aside-value">{meta?.methodologySummary || (isEn ? 'Not documented yet.' : 'مستندسازی نشده است.')}</span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Known limitations' : 'محدودیت‌های شناخته‌شده'}</span>
                      <span className="sa-aside-value">{meta?.knownLimitations || (isEn ? 'None recorded.' : 'موردی ثبت نشده است.')}</span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Reuse & licensing status' : 'وضعیت بازاستفاده و مجوز'}</span>
                      <span className="sa-aside-value">
                        {atlasLabel(REUSE_STATUS_LABELS, meta?.reusePolicy.reuseStatus, lang)}
                        {meta?.reusePolicy.licenseRef ? ` (${meta.reusePolicy.licenseRef})` : ''}
                      </span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Internal sharing' : 'اشتراک‌گذاری داخلی'}</span>
                      <span className="sa-aside-value">
                        {meta?.reusePolicy.canShareInternally === true
                          ? (isEn ? 'Permitted' : 'مجاز')
                          : meta?.reusePolicy.canShareInternally === false
                            ? (isEn ? 'Restricted' : 'محدود')
                            : (isEn ? 'Unassessed' : 'نامشخص')}
                      </span>
                    </div>
                  </div>
                </section>
                <SourceAssessmentsPanel sourceId={profile.id} />
              </>
            )}

            {tab === 'coverage' && meta && (
              <>
                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Temporal coverage & gaps' : 'پوشش زمانی و وقفه‌های تاریخی'}</h2>
                  {meta.temporalCoverage.intervals.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
                      {isEn ? 'Temporal coverage is currently unknown.' : 'بازه زمانی پوشش این منبع هنوز نامشخص است.'}
                    </p>
                  ) : (
                    <div className="sa-timeline-strip">
                      <div className="sa-timeline-bar" aria-hidden="true">
                        {meta.temporalCoverage.intervals.map((_, idx) => (
                          <div
                            key={idx}
                            className="sa-timeline-seg"
                            style={{ flex: 1 }}
                          />
                        ))}
                        {meta.temporalCoverage.knownGaps.length > 0 && (
                          <div className="sa-timeline-gap" style={{ flex: 0.35 }} />
                        )}
                      </div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem', fontSize: '0.82rem' }}>
                        {meta.temporalCoverage.intervals.map((iv, idx) => (
                          <span key={idx} className="sa-chip">
                            <span dir="ltr">{iv.startRaw} → {iv.isOpenEnded ? (isEn ? 'present' : 'اکنون') : (iv.endRaw ?? '?')}</span>
                            <span style={{ color: 'var(--ink-secondary)' }}>({iv.precision})</span>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}
                  {meta.temporalCoverage.knownGaps.length > 0 && (
                    <div className="sa-hint-box">
                      <strong>{isEn ? 'Known historical gaps:' : 'وقفه‌های تاریخی ثبت‌شده:'}</strong>
                      {meta.temporalCoverage.knownGaps.map((g, i) => (
                        <div key={i}>{g.label} — {g.reason}</div>
                      ))}
                    </div>
                  )}
                </section>

                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Geographic scope' : 'پوشش جغرافیایی'}</h2>
                  <div className="sa-kv-grid">
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Coverage level' : 'سطح پوشش'}</span>
                      <span className="sa-aside-value">{atlasLabel(GEO_LEVEL_LABELS, meta.geoScope.level, lang)}</span>
                    </div>
                    <div className="sa-field">
                      <span className="sa-aside-label">{isEn ? 'Granularity' : 'دقت جغرافیایی'}</span>
                      <span className="sa-aside-value">{meta.geoScope.granularityLabel}</span>
                    </div>
                  </div>
                  <div className="sa-active-chips">
                    {meta.geoScope.areas.map((a, i) => (
                      <span key={i} className="sa-chip">{a.label}</span>
                    ))}
                  </div>
                </section>

                <section className="sa-section">
                  <h2 className="sa-section-title">
                    <span>{isEn ? 'Declared structure (source_declared)' : 'ساختار اعلام‌شده توسط منبع (source_declared)'}</span>
                    <span className="sa-status-tag">{isEn ? 'Not observed schema' : 'غیرمشاهده‌شده در فایل واقعی'}</span>
                  </h2>
                  {!meta.declaredStructure || meta.declaredStructure.fields.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.84rem', color: 'var(--ink-secondary)' }}>
                      {isEn
                        ? 'No declared fields or variables recorded yet.'
                        : 'هنوز ساختار یا فهرست فیلد اعلام‌شده‌ای ثبت نشده است.'}
                    </p>
                  ) : (
                    <div className="sa-table-wrap">
                      <table className="sa-table is-compact">
                        <thead>
                          <tr>
                            <th>{isEn ? 'Original name' : 'نام اصلی'}</th>
                            <th>{isEn ? 'Persian label' : 'برچسب فارسی'}</th>
                            <th>{isEn ? 'Type' : 'نوع'}</th>
                            <th>{isEn ? 'Unit' : 'واحد'}</th>
                            <th>{isEn ? 'Origin' : 'منشأ'}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {meta.declaredStructure.fields.map((f) => (
                            <tr key={f.id}>
                              <td dir="ltr" style={{ fontFamily: 'ui-monospace, monospace', fontSize: '0.78rem' }}>{f.originalName}</td>
                              <td>{f.persianLabel}</td>
                              <td>{f.dataType}</td>
                              <td>{f.unit ?? '—'}</td>
                              <td><span className="sa-status-tag">{f.origin}</span></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </section>
                <SourcePublicationsPanel sourceId={profile.id} />
              </>
            )}

            {tab === 'access' && (
              <section className="sa-section">
                <div className="sa-section-title">
                  <span>{isEn ? 'Access methods' : 'روش‌های دسترسی و دریافت'}</span>
                  {profile.canEdit && (
                    <Button size="sm" onClick={() => setAmOpen(true)}>
                      <Plus size={14} />
                      <span>{isEn ? 'Add method' : 'افزودن روش دسترسی'}</span>
                    </Button>
                  )}
                </div>
                <p style={{ margin: 0, fontSize: '0.79rem', color: 'var(--ink-secondary)' }}>
                  {isEn
                    ? 'Metadata only — no live network probing, scraping, or downloads are executed here.'
                    : 'صرفاً مستندسازی روش‌های دسترسی؛ هیچ‌گونه اتصال شبکه‌ای، بررسی خودکار یا دانلود واقعی در این بخش اجرا نمی‌شود.'}
                </p>

                {profile.accessMethods.length === 0 ? (
                  <EmptyPlate
                    title={isEn ? 'No access methods recorded' : 'روش دسترسی ثبت نشده است'}
                    description={
                      isEn
                        ? 'Document a web page, API endpoint, or manual contact method.'
                        : 'می‌توانید نشانی وب، API، فایل مستقیم یا روش مکاتبه دستی را ثبت کنید.'
                    }
                  />
                ) : (
                  profile.accessMethods.map((am) => {
                    const safeLoc = am.publicLocator ? safeExternalUrl(am.publicLocator) : null
                    return (
                      <div key={am.id} className={`sa-method-card${am.isPreferred ? ' is-preferred' : ''}`}>
                        <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '0.5rem' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: '0.45rem', flexWrap: 'wrap' }}>
                            <strong>{am.displayName}</strong>
                            <span className="sa-status-tag">{atlasLabel(ACCESS_METHOD_LABELS, am.methodType, lang)}</span>
                            <span className="sa-status-tag">{atlasLabel(AUTH_LABELS, am.authRequirement, lang)}</span>
                            {am.format && <span className="sa-status-tag" dir="ltr">{am.format}</span>}
                            {am.isPreferred && (
                              <span className="sa-status-tag is-accent">
                                <Star size={11} />
                                {isEn ? 'Preferred' : 'ترجیحی'}
                              </span>
                            )}
                          </div>
                          {profile.canEdit && (
                            <div className="sa-toolbar-group">
                              {!am.isPreferred && (
                                <Button size="sm" variant="ghost" onClick={() => preferAmMut.mutate(am.id)}>
                                  {isEn ? 'Set preferred' : 'انتخاب به‌عنوان ترجیحی'}
                                </Button>
                              )}
                              <Button
                                size="sm"
                                variant="ghost"
                                aria-label={isEn ? 'Delete method' : 'حذف روش'}
                                onClick={() => deleteAmMut.mutate(am.id)}
                              >
                                <Trash2 size={14} />
                              </Button>
                            </div>
                          )}
                        </div>
                        {am.publicLocator ? (
                          <div className="sa-locator-line">
                            <span>{am.publicLocator}</span>
                            <div style={{ display: 'flex', gap: '0.35rem' }}>
                              <Button size="sm" variant="ghost" onClick={() => void copyLocator(am.publicLocator!)}>
                                <ClipboardCopy size={13} />
                              </Button>
                              {safeLoc && (
                                <a
                                  href={safeLoc}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  style={{ color: 'var(--accent)', display: 'inline-flex', alignItems: 'center' }}
                                >
                                  <ExternalLink size={13} />
                                </a>
                              )}
                            </div>
                          </div>
                        ) : am.isSensitiveInternalLocation ? (
                          <div style={{ fontSize: '0.78rem', color: 'var(--ink-secondary)' }}>
                            {isEn ? 'Internal network location hidden for your role.' : 'نشانی شبکه داخلی برای نقش شما پنهان شده است.'}
                          </div>
                        ) : null}
                        {am.notes && <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--ink-secondary)' }}>{am.notes}</p>}
                      </div>
                    )
                  })
                )}
              </section>
            )}

            {tab === 'linked' && (
              <>
                <section className="sa-section">
                  <div className="sa-section-title">
                    <span>{isEn ? 'Linked projects' : 'پروژه‌های مرتبط'}</span>
                    {profile.canEdit && (
                      <Button size="sm" variant="secondary" onClick={() => setLinkProjOpen(true)}>
                        <Link2 size={14} />
                        <span>{isEn ? 'Link project' : 'اتصال به پروژه'}</span>
                      </Button>
                    )}
                  </div>
                  {profile.linkedProjects.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                      {isEn ? 'Not linked to any project yet.' : 'این منبع هنوز به پروژه‌ای متصل نشده است.'}
                    </p>
                  ) : (
                    profile.linkedProjects.map((p) => (
                      <div key={p.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.85rem' }}>
                        <Link to={`/workspaces/${p.workspaceId}/projects/${p.id}`} style={{ color: 'var(--accent)', fontWeight: 500 }}>
                          {p.name}
                        </Link>
                        <span className="sa-status-tag">{p.executionStatus}</span>
                      </div>
                    ))
                  )}
                </section>

                <section className="sa-section">
                  <h2 className="sa-section-title">{isEn ? 'Linked data assets' : 'دارایی‌های داده مشتق‌شده'}</h2>
                  {profile.linkedAssets.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                      {isEn ? 'No data assets derived yet.' : 'هنوز دارایی داده‌ای از این منبع ثبت نشده است.'}
                    </p>
                  ) : (
                    profile.linkedAssets.map((a) => (
                      <div key={a.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.85rem' }}>
                        <span>{a.name}</span>
                        <span className="sa-status-tag">{a.lifecycleStage}{a.versionLabel ? ` · ${a.versionLabel}` : ''}</span>
                      </div>
                    ))
                  )}
                </section>

                <section className="sa-section">
                  <div className="sa-section-title">
                    <span>{isEn ? 'Related tasks' : 'فعالیت‌های بررسی مرتبط'}</span>
                    {profile.canEdit && (
                      <Button size="sm" variant="secondary" onClick={() => setTaskOpen(true)}>
                        <Plus size={14} />
                        <span>{isEn ? 'Create task' : 'ایجاد فعالیت بررسی'}</span>
                      </Button>
                    )}
                  </div>
                  {profile.relatedTasks.length === 0 ? (
                    <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                      {isEn ? 'No investigation tasks created yet.' : 'فعالیت بررسی برای این منبع ثبت نشده است.'}
                    </p>
                  ) : (
                    profile.relatedTasks.map((t) => (
                      <div key={t.id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: '0.85rem' }}>
                        <span>{t.title}</span>
                        <span className="sa-status-tag">{t.status} · {t.assigneeNames.join('، ')}</span>
                      </div>
                    ))
                  )}
                </section>
                <SourceRelationshipsPanel sourceId={profile.id} />
              </>
            )}

            {tab === 'notes' && (
              <section className="sa-section">
                <h2 className="sa-section-title">{isEn ? 'Internal research notes & reviews' : 'یادداشت‌ها و بررسی‌های داخلی'}</h2>
                <CollaborationThread
                  entityKind="source"
                  entityId={profile.id}
                  allowExternalToggle={false}
                  defaultAudience="internal"
                />
              </section>
            )}

            {tab === 'history' && (
              <section className="sa-section">
                <h2 className="sa-section-title">{isEn ? 'Change & verification history' : 'تاریخچه تغییرات و بازبینی‌ها'}</h2>
                {profile.events.length === 0 ? (
                  <p style={{ margin: 0, fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>
                    {isEn ? 'No recorded events yet.' : 'هنوز رویدادی ثبت نشده است.'}
                  </p>
                ) : (
                  profile.events.map((ev) => (
                    <div key={ev.id} className="sa-aside-block">
                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}>
                        <strong>{ev.actorName}</strong>
                        <span className="sa-item-code" dir="ltr">{ev.createdAt.slice(0, 10)}</span>
                      </div>
                      <span style={{ fontSize: '0.83rem', color: 'var(--ink-secondary)' }}>{ev.summary}</span>
                    </div>
                  ))
                )}
              </section>
            )}
          </div>

          {/* Sticky summary sidebar with independent statuses */}
          <aside className="sa-profile-aside" aria-label={isEn ? 'Source status summary' : 'خلاصه وضعیت منبع'}>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Research status' : 'وضعیت بررسی'}</span>
              <span className="sa-status-tag">{atlasLabel(RESEARCH_STATUS_LABELS, meta?.researchStatus, lang)}</span>
            </div>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Lifecycle' : 'وضعیت چرخه عمر'}</span>
              <span className="sa-status-tag">{atlasLabel(LIFECYCLE_STATUS_LABELS, meta?.lifecycleStatus, lang)}</span>
            </div>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Technical accessibility' : 'دسترس‌پذیری فنی'}</span>
              <span className="sa-status-tag">{atlasLabel(ACCESSIBILITY_LABELS, meta?.technicalAccessibility, lang)}</span>
            </div>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Derived acquisition' : 'وضعیت دریافت (مشتق)'}</span>
              <span className="sa-status-tag">{atlasLabel(ACQUISITION_DERIVED_LABELS, profile.acquisitionStatus, lang)}</span>
            </div>
            {safeMainUrl && (
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Primary URL' : 'نشانی اصلی'}</span>
                <a href={safeMainUrl} target="_blank" rel="noopener noreferrer" style={{ fontSize: '0.78rem', color: 'var(--accent)', wordBreak: 'break-all' }} dir="ltr">
                  {safeMainUrl}
                </a>
              </div>
            )}
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Researcher' : 'پژوهشگر مسئول'}</span>
              <span className="sa-aside-value">{profile.responsible.researcherName ?? '—'}</span>
            </div>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Team' : 'تیم مسئول'}</span>
              <span className="sa-aside-value">{profile.responsible.teamName ?? '—'}</span>
            </div>
            <div className="sa-aside-block">
              <span className="sa-aside-label">{isEn ? 'Last verified' : 'آخرین بازبینی'}</span>
              <span className="sa-aside-value" dir="ltr">
                {meta?.lastVerifiedAt ? meta.lastVerifiedAt.slice(0, 10) : (isEn ? 'Not verified' : 'بازبینی‌نشده')}
              </span>
            </div>
            {profile.canEdit && profile.options.collections.length > 0 && (
              <div className="sa-aside-block">
                <span className="sa-aside-label">{isEn ? 'Add to collection' : 'افزودن به مجموعه'}</span>
                <select
                  className="sa-select"
                  defaultValue=""
                  onChange={(e) => {
                    if (e.target.value) {
                      addToColMut.mutate(e.target.value)
                      e.target.value = ''
                    }
                  }}
                >
                  <option value="">{isEn ? 'Choose collection…' : 'انتخاب مجموعه…'}</option>
                  {profile.options.collections.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </div>
            )}
          </aside>
        </div>

        {/* Add Access Method Dialog */}
        <Dialog open={amOpen} onClose={() => setAmOpen(false)} title={isEn ? 'Add access method' : 'افزودن روش دسترسی'}>
          <div className="sa-form-grid">
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-am-name">{isEn ? 'Label' : 'عنوان روش'}</label>
              <input id="sa-am-name" className="sa-input" value={amName} onChange={(e) => setAmName(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-am-type">{isEn ? 'Type' : 'نوع روش'}</label>
              <select id="sa-am-type" className="sa-select" value={amType} onChange={(e) => setAmType(e.target.value as SourceAccessMethodType)}>
                {Object.keys(ACCESS_METHOD_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(ACCESS_METHOD_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-am-auth">{isEn ? 'Auth' : 'احراز هویت'}</label>
              <select id="sa-am-auth" className="sa-select" value={amAuth} onChange={(e) => setAmAuth(e.target.value as SourceAuthRequirement)}>
                {Object.keys(AUTH_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(AUTH_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-am-url">{isEn ? 'Public locator (http/https)' : 'نشانی عمومی (بدون کلید یا گذرواژه)'}</label>
              <input id="sa-am-url" className="sa-input" dir="ltr" value={amUrl} onChange={(e) => setAmUrl(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-am-fmt">{isEn ? 'Format' : 'قالب'}</label>
              <input id="sa-am-fmt" className="sa-input" dir="ltr" value={amFormat} onChange={(e) => setAmFormat(e.target.value)} />
            </div>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.82rem', alignSelf: 'end' }}>
              <input type="checkbox" checked={amPref} onChange={(e) => setAmPref(e.target.checked)} />
              <span>{isEn ? 'Mark as preferred' : 'روش ترجیحی'}</span>
            </label>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-am-notes">{isEn ? 'Notes' : 'توضیحات'}</label>
              <textarea id="sa-am-notes" className="sa-textarea" value={amNotes} onChange={(e) => setAmNotes(e.target.value)} />
            </div>
            <div className="sa-form-col-full" style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setAmOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!amName.trim() || addAmMut.isPending} onClick={() => addAmMut.mutate()}>
                {isEn ? 'Save' : 'ثبت'}
              </Button>
            </div>
          </div>
        </Dialog>

        {/* Link Project Dialog */}
        <Dialog open={linkProjOpen} onClose={() => setLinkProjOpen(false)} title={isEn ? 'Link source to project' : 'اتصال منبع به پروژه'}>
          <div className="sa-page" style={{ gap: '0.75rem' }}>
            <select className="sa-select" value={selectedProjId} onChange={(e) => setSelectedProjId(e.target.value)}>
              <option value="">{isEn ? 'Select project…' : 'انتخاب پروژه…'}</option>
              {profile.options.projects.map((p) => (
                <option key={p.id} value={p.id}>{p.name}</option>
              ))}
            </select>
            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setLinkProjOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!selectedProjId || linkProjMut.isPending} onClick={() => linkProjMut.mutate()}>
                {isEn ? 'Link' : 'اتصال'}
              </Button>
            </div>
          </div>
        </Dialog>

        {/* Create Investigation Task Dialog */}
        <Dialog
          open={taskOpen}
          onClose={() => setTaskOpen(false)}
          title={isEn ? 'Create investigation task' : 'ایجاد فعالیت بررسی منبع'}
          description={
            isEn
              ? 'Creates a real project task linked to this source so it appears in the assignee’s personal workspace.'
              : 'یک فعالیت واقعی در پروژه انتخاب‌شده ایجاد و به این منبع متصل می‌شود تا در فضای شخصی مسئول نمایش یابد.'
          }
        >
          <div className="sa-form-grid">
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-task-proj">{isEn ? 'Project' : 'پروژه'}</label>
              <select id="sa-task-proj" className="sa-select" value={taskProjId} onChange={(e) => setTaskProjId(e.target.value)}>
                <option value="">{isEn ? 'Select project…' : 'انتخاب پروژه…'}</option>
                {profile.options.projects.map((p) => (
                  <option key={p.id} value={p.id}>{p.name}</option>
                ))}
              </select>
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-task-title">{isEn ? 'Task title' : 'عنوان فعالیت'}</label>
              <input
                id="sa-task-title"
                className="sa-input"
                value={taskTitle}
                onChange={(e) => setTaskTitle(e.target.value)}
                placeholder={isEn ? `Verify ${profile.name}` : `بررسی فراداده و دسترسی ${profile.name}`}
              />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-task-user">{isEn ? 'Assignee' : 'مسئول'}</label>
              <select id="sa-task-user" className="sa-select" value={taskAssigneeId} onChange={(e) => setTaskAssigneeId(e.target.value)}>
                <option value="">{isEn ? 'Current user' : 'کاربر فعلی'}</option>
                {profile.options.users.map((u) => (
                  <option key={u.id} value={u.id}>{u.name}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-task-due">{isEn ? 'Due date (YYYY-MM-DD)' : 'سررسید'}</label>
              <input id="sa-task-due" type="date" className="sa-input" value={taskDueAt} onChange={(e) => setTaskDueAt(e.target.value)} />
            </div>
            <div className="sa-form-col-full" style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setTaskOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button
                disabled={!taskProjId || createTaskMut.isPending}
                onClick={() => createTaskMut.mutate()}
              >
                {isEn ? 'Create task' : 'ایجاد فعالیت'}
              </Button>
            </div>
          </div>
        </Dialog>
      </div>
    </PageContainer>
  )
}
