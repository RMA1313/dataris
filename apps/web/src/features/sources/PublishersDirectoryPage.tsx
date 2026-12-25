import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, Building2, Globe, Plus, RotateCcw, Search } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import { SectionTabs } from '../../shared/ui/SectionTabs'
import { Button } from '../../shared/ui/Button'
import { Dialog } from '../../shared/ui/Dialog'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { safeExternalUrl } from '../../shared/security/url'
import { isPreviewMode } from '../../shared/runtime'
import type { PlatformType, PublisherType } from '../../preview/domain/sourceAtlasTypes'
import {
  archiveOrRestorePublisher,
  createPlatform,
  createPublisher,
  fetchPublishersDirectory,
  invalidateSourceAtlasQueries,
  IS_SOURCE_PREVIEW_BUILD,
  sourceAtlasQueryKey,
} from './source-atlas-api'
import { PLATFORM_TYPE_LABELS, PUBLISHER_TYPE_LABELS, atlasLabel } from './sourceAtlasLabels'
import { PublisherMonogram } from './SourceIdentityMarks'
import './sourceAtlas.css'

export function PublishersDirectoryPage() {
  if (!IS_SOURCE_PREVIEW_BUILD || !isPreviewMode()) {
    return (
      <PageContainer family="editorial">
        <EmptyPlate
          title="دایرکتوری ناشران و بسترها در حالت پیش‌نمایش در دسترس است"
          description="برای بررسی کامل ناشران، بسترهای انتشار و ارتباط آن‌ها با منابع، حالت پیش‌نمایش را فعال کنید."
        />
      </PageContainer>
    )
  }
  return <PreviewPublishersDirectory />
}

function PreviewPublishersDirectory() {
  const { i18n } = useTranslation()
  const lang = i18n.language
  const isEn = lang.startsWith('en')
  const queryClient = useQueryClient()

  const [tab, setTab] = useState<'publishers' | 'platforms'>('publishers')
  const [q, setQ] = useState('')
  const [includeArchived, setIncludeArchived] = useState(false)
  const [pubOpen, setPubOpen] = useState(false)
  const [platOpen, setPlatOpen] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [errorMsg, setErrorMsg] = useState<string | null>(null)

  // New publisher form
  const [pubName, setPubName] = useState('')
  const [pubOrig, setPubOrig] = useState('')
  const [pubAcronyms, setPubAcronyms] = useState('')
  const [pubType, setPubType] = useState<PublisherType>('national_stat')
  const [pubCountry, setPubCountry] = useState('')
  const [pubSector, setPubSector] = useState('')
  const [pubWeb, setPubWeb] = useState('')
  const [pubProv, setPubProv] = useState(true)

  // New platform form
  const [plName, setPlName] = useState('')
  const [plType, setPlType] = useState<PlatformType>('open_data_portal')
  const [plUrl, setPlUrl] = useState('')
  const [plPubIds, setPlPubIds] = useState<string[]>([])
  const [plDesc, setPlDesc] = useState('')

  const dirQuery = useQuery({
    queryKey: sourceAtlasQueryKey('publishers', q, includeArchived),
    queryFn: () => fetchPublishersDirectory(q, includeArchived),
    staleTime: 0,
  })

  const refresh = (msg: string) => {
    invalidateSourceAtlasQueries(queryClient)
    setErrorMsg(null)
    setNotice(msg)
  }

  const createPubMut = useMutation({
    mutationFn: () =>
      createPublisher({
        name: pubName.trim(),
        originalName: pubOrig.trim() || undefined,
        acronyms: pubAcronyms.split(/[,،]/).map((x) => x.trim()).filter(Boolean),
        publisherType: pubType,
        establishmentCountry: pubCountry.trim() || undefined,
        sector: pubSector.trim() || undefined,
        website: pubWeb.trim() || undefined,
        isProvisional: pubProv,
      }),
    onSuccess: () => {
      setPubOpen(false)
      setPubName('')
      setPubOrig('')
      setPubAcronyms('')
      setPubCountry('')
      setPubSector('')
      setPubWeb('')
      refresh(isEn ? 'Publisher created.' : 'ناشر جدید ثبت شد.')
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const archiveMut = useMutation({
    mutationFn: ({ id, restore }: { id: string; restore: boolean }) =>
      archiveOrRestorePublisher(id, restore),
    onSuccess: (_, vars) =>
      refresh(
        vars.restore
          ? (isEn ? 'Publisher restored.' : 'ناشر بازیابی شد.')
          : (isEn ? 'Publisher archived non-destructively (linked sources preserved).' : 'ناشر بایگانی شد و همه منابع مرتبط حفظ شدند.'),
      ),
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const createPlatMut = useMutation({
    mutationFn: () =>
      createPlatform({
        name: plName.trim(),
        platformType: plType,
        primaryUrl: plUrl.trim() || undefined,
        publisherIds: plPubIds,
        description: plDesc.trim() || undefined,
      }),
    onSuccess: () => {
      setPlatOpen(false)
      setPlName('')
      setPlUrl('')
      setPlPubIds([])
      setPlDesc('')
      refresh(isEn ? 'Platform registered.' : 'بستر انتشار جدید ثبت شد.')
    },
    onError: (err: Error) => setErrorMsg(err.message),
  })

  const data = dirQuery.data

  return (
    <PageContainer family="editorial">
      <div className="sa-page">
        <PageHeader
          breadcrumbs={[
            { label: isEn ? 'Source Atlas' : 'اطلس منابع', to: '/sources' },
            { label: isEn ? 'Publishers & Platforms' : 'ناشران و بسترهای انتشار' },
          ]}
          eyebrow={isEn ? 'Source Governance' : 'مدیریت مرجع منابع'}
          title={isEn ? 'Publishers & Publishing Platforms' : 'ناشران و بسترهای انتشار'}
          description={
            isEn
              ? 'Distinguish data-producing organizations from the portals, API hubs, and repositories hosting their sources.'
              : 'تفکیک سازمان تولیدکننده و ناشر داده از بسترها، پرتال‌ها و مخازن انتشاردهنده منابع.'
          }
          actions={
            data?.canEdit ? (
              <div className="sa-toolbar-group">
                <Button variant="secondary" size="sm" onClick={() => setPlatOpen(true)}>
                  <Globe size={14} />
                  <span>{isEn ? 'New platform' : 'ثبت بستر انتشار'}</span>
                </Button>
                <Button size="sm" onClick={() => setPubOpen(true)}>
                  <Plus size={14} />
                  <span>{isEn ? 'New publisher' : 'ثبت ناشر جدید'}</span>
                </Button>
              </div>
            ) : undefined
          }
        />

        <SourceAtlasSubNav />

        {notice && (
          <div className="sa-bulk-bar" role="status">
            <span>{notice}</span>
            <Button size="sm" variant="ghost" onClick={() => setNotice(null)}>{isEn ? 'Close' : 'بستن'}</Button>
          </div>
        )}
        {errorMsg && <div className="sa-error-box" role="alert">{errorMsg}</div>}

        <div className="sa-search-bar">
          <Search size={17} style={{ color: 'var(--ink-secondary)' }} aria-hidden="true" />
          <input
            type="search"
            className="sa-search-input"
            placeholder={isEn ? 'Search publishers, acronyms, alternate names, countries…' : 'جستجوی نام ناشر، مخفف، نام‌های جایگزین، حوزه یا کشور…'}
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <label style={{ display: 'flex', alignItems: 'center', gap: '0.35rem', fontSize: '0.79rem', cursor: 'pointer' }}>
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
            />
            <span>{isEn ? 'Show archived' : 'نمایش بایگانی‌شده'}</span>
          </label>
        </div>

        <SectionTabs<'publishers' | 'platforms'>
          ariaLabel={isEn ? 'Publishers and platforms tabs' : 'بخش‌های دایرکتوری'}
          activeId={tab}
          onChange={setTab}
          items={[
            { id: 'publishers', label: isEn ? 'Publishers' : 'ناشران', count: data?.items.length ?? 0 },
            { id: 'platforms', label: isEn ? 'Publishing platforms' : 'بسترهای انتشار', count: data?.platforms.length ?? 0 },
          ]}
        />

        {dirQuery.isLoading && <LoadingPlates count={4} />}
        {dirQuery.isError && <ErrorNotice message="دریافت فهرست ناشران با خطا مواجه شد." onRetry={() => void dirQuery.refetch()} />}

        {!dirQuery.isLoading && !dirQuery.isError && tab === 'publishers' && (
          <div className="sa-pub-grid">
            {(data?.items ?? []).map((pub) => {
              const safeWeb = safeExternalUrl(pub.website)
              return (
                <article key={pub.id} className="sa-pub-card">
                  <div style={{ display: 'flex', alignItems: 'start', gap: '0.7rem' }}>
                    <PublisherMonogram
                      seed={pub.id}
                      name={pub.name}
                      acronym={pub.acronyms[0]}
                    />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', flexWrap: 'wrap' }}>
                        <strong style={{ fontSize: '0.93rem' }}>{pub.name}</strong>
                        {pub.lifecycleStatus === 'archived' && (
                          <span className="sa-status-tag is-warn">{isEn ? 'Archived' : 'بایگانی‌شده'}</span>
                        )}
                        {pub.lifecycleStatus === 'provisional' && (
                          <span className="sa-status-tag is-accent">{isEn ? 'Provisional' : 'موقت'}</span>
                        )}
                      </div>
                      <div className="sa-item-orig">
                        {atlasLabel(PUBLISHER_TYPE_LABELS, pub.publisherType, lang)} · {pub.establishmentCountry}
                      </div>
                      {pub.acronyms.length > 0 && (
                        <div className="sa-item-code" dir="ltr">{pub.acronyms.join(' / ')}</div>
                      )}
                    </div>
                  </div>
                  {pub.description && (
                    <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--ink-secondary)', lineHeight: 1.55 }}>
                      {pub.description}
                    </p>
                  )}
                  <div className="sa-item-meta">
                    <Link to={`/sources?publisherId=${encodeURIComponent(pub.id)}`} style={{ color: 'var(--accent)', fontWeight: 500 }}>
                      {isEn ? `${pub.sourceCount} sources` : `${pub.sourceCount} منبع`}
                    </Link>
                    <span>{isEn ? `${pub.platformCount} platforms` : `${pub.platformCount} بستر`}</span>
                    <span>{isEn ? `${pub.derivedAssetCount} assets` : `${pub.derivedAssetCount} دارایی`}</span>
                    {safeWeb && (
                      <a href={safeWeb} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--accent)' }}>
                        {isEn ? 'Website' : 'وبگاه'}
                      </a>
                    )}
                  </div>
                  {data?.canEdit && (
                    <div style={{ display: 'flex', justifyContent: 'flex-end', paddingBlockStart: '0.35rem', borderBlockStart: '1px solid var(--border)' }}>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => archiveMut.mutate({ id: pub.id, restore: pub.lifecycleStatus === 'archived' })}
                      >
                        {pub.lifecycleStatus === 'archived' ? <RotateCcw size={13} /> : <Archive size={13} />}
                        <span>{pub.lifecycleStatus === 'archived' ? (isEn ? 'Restore' : 'بازیابی') : (isEn ? 'Archive' : 'بایگانی')}</span>
                      </Button>
                    </div>
                  )}
                </article>
              )
            })}
          </div>
        )}

        {!dirQuery.isLoading && !dirQuery.isError && tab === 'platforms' && (
          <div className="sa-pub-grid">
            {(data?.platforms ?? []).map((pl) => {
              const safeUrl = pl.primaryUrl ? safeExternalUrl(pl.primaryUrl) : null
              return (
                <article key={pl.id} className="sa-pub-card">
                  <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                    <Building2 size={18} style={{ color: 'var(--ink-secondary)' }} aria-hidden="true" />
                    <strong style={{ fontSize: '0.93rem' }}>{pl.name}</strong>
                  </div>
                  <div className="sa-item-orig">
                    {atlasLabel(PLATFORM_TYPE_LABELS, pl.platformType, lang)}
                  </div>
                  {pl.description && (
                    <p style={{ margin: 0, fontSize: '0.8rem', color: 'var(--ink-secondary)', lineHeight: 1.55 }}>
                      {pl.description}
                    </p>
                  )}
                  <div className="sa-active-chips">
                    {pl.publisherNames.map((pn, i) => (
                      <span key={i} className="sa-chip">{pn}</span>
                    ))}
                  </div>
                  <div className="sa-item-meta">
                    <Link to={`/sources?platformId=${encodeURIComponent(pl.id)}`} style={{ color: 'var(--accent)', fontWeight: 500 }}>
                      {isEn ? `${pl.sourceCount} sources` : `${pl.sourceCount} منبع`}
                    </Link>
                    {safeUrl && (
                      <a href={safeUrl} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--accent)' }} dir="ltr">
                        {safeUrl}
                      </a>
                    )}
                  </div>
                </article>
              )
            })}
          </div>
        )}

        {/* Create Publisher Dialog */}
        <Dialog open={pubOpen} onClose={() => setPubOpen(false)} title={isEn ? 'Register publisher' : 'ثبت ناشر جدید'}>
          <div className="sa-form-grid">
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-pub-name">{isEn ? 'Name' : 'نام ناشر'}</label>
              <input id="sa-pub-name" className="sa-input" value={pubName} onChange={(e) => setPubName(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-orig">{isEn ? 'Original name' : 'نام اصلی'}</label>
              <input id="sa-pub-orig" className="sa-input" value={pubOrig} onChange={(e) => setPubOrig(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-acr">{isEn ? 'Acronyms (comma-separated)' : 'نام‌های اختصاری'}</label>
              <input id="sa-pub-acr" className="sa-input" dir="ltr" value={pubAcronyms} onChange={(e) => setPubAcronyms(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-type">{isEn ? 'Type' : 'نوع سازمان'}</label>
              <select id="sa-pub-type" className="sa-select" value={pubType} onChange={(e) => setPubType(e.target.value as PublisherType)}>
                {Object.keys(PUBLISHER_TYPE_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(PUBLISHER_TYPE_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-country">{isEn ? 'Country' : 'کشور'}</label>
              <input id="sa-pub-country" className="sa-input" value={pubCountry} onChange={(e) => setPubCountry(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-sector">{isEn ? 'Sector' : 'حوزه فعالیت'}</label>
              <input id="sa-pub-sector" className="sa-input" value={pubSector} onChange={(e) => setPubSector(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pub-web">{isEn ? 'Website' : 'وبگاه رسمی'}</label>
              <input id="sa-pub-web" className="sa-input" dir="ltr" value={pubWeb} onChange={(e) => setPubWeb(e.target.value)} />
            </div>
            <label className="sa-form-col-full" style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.82rem' }}>
              <input type="checkbox" checked={pubProv} onChange={(e) => setPubProv(e.target.checked)} />
              <span>{isEn ? 'Mark as provisional' : 'ثبت به‌عنوان ناشر موقت تا بررسی نهایی'}</span>
            </label>
            <div className="sa-form-col-full" style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setPubOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!pubName.trim() || createPubMut.isPending} onClick={() => createPubMut.mutate()}>
                {isEn ? 'Save' : 'ثبت'}
              </Button>
            </div>
          </div>
        </Dialog>

        {/* Create Platform Dialog */}
        <Dialog open={platOpen} onClose={() => setPlatOpen(false)} title={isEn ? 'Register publishing platform' : 'ثبت بستر انتشار'}>
          <div className="sa-form-grid">
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-pl-name">{isEn ? 'Platform name' : 'نام بستر انتشار'}</label>
              <input id="sa-pl-name" className="sa-input" value={plName} onChange={(e) => setPlName(e.target.value)} />
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pl-type">{isEn ? 'Platform type' : 'نوع بستر'}</label>
              <select id="sa-pl-type" className="sa-select" value={plType} onChange={(e) => setPlType(e.target.value as PlatformType)}>
                {Object.keys(PLATFORM_TYPE_LABELS).map((k) => (
                  <option key={k} value={k}>{atlasLabel(PLATFORM_TYPE_LABELS, k, lang)}</option>
                ))}
              </select>
            </div>
            <div className="sa-field">
              <label htmlFor="sa-pl-url">{isEn ? 'Primary URL' : 'نشانی اصلی'}</label>
              <input id="sa-pl-url" className="sa-input" dir="ltr" value={plUrl} onChange={(e) => setPlUrl(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <label htmlFor="sa-pl-desc">{isEn ? 'Description' : 'توضیحات'}</label>
              <textarea id="sa-pl-desc" className="sa-textarea" value={plDesc} onChange={(e) => setPlDesc(e.target.value)} />
            </div>
            <div className="sa-field sa-form-col-full">
              <span className="sa-field-label">{isEn ? 'Related publishers (multi-select)' : 'ناشران مرتبط (چندانتخابی)'}</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                {(data?.items ?? []).map((p) => (
                  <label key={p.id} style={{ display: 'inline-flex', alignItems: 'center', gap: '0.3rem', fontSize: '0.78rem' }}>
                    <input
                      type="checkbox"
                      checked={plPubIds.includes(p.id)}
                      onChange={() =>
                        setPlPubIds((prev) =>
                          prev.includes(p.id) ? prev.filter((x) => x !== p.id) : [...prev, p.id],
                        )
                      }
                    />
                    <span>{p.name}</span>
                  </label>
                ))}
              </div>
            </div>
            <div className="sa-form-col-full" style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <Button variant="secondary" onClick={() => setPlatOpen(false)}>{isEn ? 'Cancel' : 'انصراف'}</Button>
              <Button disabled={!plName.trim() || createPlatMut.isPending} onClick={() => createPlatMut.mutate()}>
                {isEn ? 'Save' : 'ثبت'}
              </Button>
            </div>
          </div>
        </Dialog>
      </div>
    </PageContainer>
  )
}
