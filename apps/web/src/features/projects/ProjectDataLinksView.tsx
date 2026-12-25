import { useMemo, useState, type FormEvent } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { Trash2 } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { toPersianDigits } from '../../shared/calendar/jalali'
import { Button } from '../../shared/ui/Button'
import {
  addProjectDataLink,
  invalidatePlanningQueries,
  removeProjectDataLink,
  type PlanningBundleDTO,
} from './planning-api'
import { DATA_RELATION_LABELS, pLabel } from './planningLabels'
import './planning.css'

export interface ProjectDataLinksViewProps {
  bundle: PlanningBundleDTO
  onToast: (msg: string) => void
}

export function ProjectDataLinksView({ bundle, onToast }: ProjectDataLinksViewProps) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const qc = useQueryClient()
  const fmt = (n: number) => (isFa ? toPersianDigits(n) : String(n))

  const [entityKind, setEntityKind] = useState<'asset' | 'source'>('asset')
  const [entityId, setEntityId] = useState(bundle.linkableAssets[0]?.id ?? '')
  const [relationKind, setRelationKind] = useState('reused_asset')
  const [pinnedVersionId, setPinnedVersionId] = useState('')
  const [note, setNote] = useState('')

  const selectedAsset = useMemo(
    () => (entityKind === 'asset' ? bundle.linkableAssets.find((a) => a.id === entityId) ?? null : null),
    [entityKind, entityId, bundle.linkableAssets],
  )

  const handleAdd = async (e: FormEvent) => {
    e.preventDefault()
    if (!entityId) return
    try {
      await addProjectDataLink(bundle.projectId, {
        entityKind,
        entityId,
        relationKind,
        pinnedVersionId: pinnedVersionId || null,
        note: note.trim(),
      })
      setNote('')
      setPinnedVersionId('')
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'ارتباط داده ثبت شد (بدون کپی یا انتقال مالکیت).' : 'Data link added (no file copy or ownership transfer).')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  const handleRemove = async (linkId: string) => {
    try {
      await removeProjectDataLink(bundle.projectId, linkId)
      invalidatePlanningQueries(qc, bundle.projectId)
      onToast(isFa ? 'ارتباط پروژه حذف شد؛ دارایی اصلی محفوظ ماند.' : 'Relationship removed; underlying asset preserved.')
    } catch (err) {
      onToast(err instanceof Error ? err.message : 'Error')
    }
  }

  return (
    <div className="pl-stack">
      <div className="pl-banner">
        <span>
          {isFa
            ? 'ارتباط پروژه به معنای مالکیت یا مجوز خودکار دسترسی نیست. نسخه‌های قفل‌شده با انتشار نسخه جدید به‌صورت خودکار تغییر نمی‌کنند و نام سایر کارفرمایان نمایش داده نمی‌شود.'
            : 'A project link does not imply ownership or grant access. Pinned versions never auto-update and other clients remain strictly hidden.'}
        </span>
      </div>

      {bundle.canEdit && (
        <form className="pl-form-grid" onSubmit={handleAdd}>
          <label className="pl-field">
            <span>{isFa ? 'نوع موجودیت' : 'Entity kind'}</span>
            <select
              className="pl-select"
              value={entityKind}
              onChange={(e) => {
                const next = e.target.value as 'asset' | 'source'
                setEntityKind(next)
                setEntityId(next === 'asset' ? (bundle.linkableAssets[0]?.id ?? '') : (bundle.linkableSources[0]?.id ?? ''))
                setPinnedVersionId('')
              }}
            >
              <option value="asset">{isFa ? 'دارایی داده موجود' : 'Existing asset'}</option>
              <option value="source">{isFa ? 'منبع بیرونی' : 'External source'}</option>
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'انتخاب' : 'Select'}</span>
            <select className="pl-select" value={entityId} onChange={(e) => { setEntityId(e.target.value); setPinnedVersionId('') }}>
              {(entityKind === 'asset' ? bundle.linkableAssets : bundle.linkableSources).map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </label>
          <label className="pl-field">
            <span>{isFa ? 'نوع ارتباط' : 'Relation'}</span>
            <select className="pl-select" value={relationKind} onChange={(e) => setRelationKind(e.target.value)}>
              {Object.keys(DATA_RELATION_LABELS).map((k) => <option key={k} value={k}>{pLabel(DATA_RELATION_LABELS, k, i18n.language)}</option>)}
            </select>
          </label>
          {selectedAsset && selectedAsset.versions.length > 0 && (
            <label className="pl-field">
              <span>{isFa ? 'قفل نسخه (اختیاری)' : 'Pin version (optional)'}</span>
              <select className="pl-select" value={pinnedVersionId} onChange={(e) => setPinnedVersionId(e.target.value)}>
                <option value="">{isFa ? 'بدون قفل نسخه' : 'No pin'}</option>
                {selectedAsset.versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
              </select>
            </label>
          )}
          <label className="pl-field">
            <span>{isFa ? 'یادداشت' : 'Note'}</span>
            <input className="pl-input" value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
          <div style={{ display: 'flex', alignItems: 'flex-end' }}>
            <Button type="submit" variant="default" size="sm">{isFa ? 'افزودن ارتباط' : 'Link entity'}</Button>
          </div>
        </form>
      )}

      <div className="pl-table-wrap">
        <table className="pl-table">
          <thead>
            <tr>
              <th>{isFa ? 'داده / منبع' : 'Entity'}</th>
              <th>{isFa ? 'نوع ارتباط' : 'Relationship'}</th>
              <th>{isFa ? 'نسخه قفل‌شده' : 'Pinned version'}</th>
              <th>{isFa ? 'استفاده مشترک' : 'Shared usage'}</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {bundle.dataLinks.length === 0 ? (
              <tr><td colSpan={5} className="pl-dim-note">{isFa ? 'ارتباط داده‌ای ثبت نشده است.' : 'No linked data yet.'}</td></tr>
            ) : (
              bundle.dataLinks.map((lnk) => (
                <tr key={lnk.id}>
                  <td>
                    <div style={{ fontWeight: 600 }}>{lnk.label}</div>
                    {lnk.note && <div className="pl-dim-note">{lnk.note}</div>}
                  </td>
                  <td><span className="pl-tag">{pLabel(DATA_RELATION_LABELS, lnk.relationKind, i18n.language)}</span></td>
                  <td className="pl-num">
                    {lnk.pinnedVersionLabel ? (
                      <>
                        <span className="pl-tag is-ok">{lnk.pinnedVersionLabel}</span>
                        {lnk.hasNewerVersion && (
                          <div className="pl-dim-note">{isFa ? `نسخه جدیدتر موجود است (${lnk.latestVersionLabel}) — تغییر خودکار انجام نشد.` : `Newer available (${lnk.latestVersionLabel})`}</div>
                        )}
                      </>
                    ) : (
                      <span className="pl-dim-note">—</span>
                    )}
                  </td>
                  <td className="pl-num">
                    {lnk.sharedProjectCount > 1
                      ? isFa ? `${fmt(lnk.sharedProjectCount)} پروژه (ایزوله)` : `${lnk.sharedProjectCount} projects (isolated)`
                      : isFa ? 'اختصاصی' : 'Single'}
                  </td>
                  <td>
                    {bundle.canEdit && (
                      <Button type="button" variant="ghost" size="sm" onClick={() => void handleRemove(lnk.id)} aria-label={isFa ? 'حذف ارتباط' : 'Remove link'}>
                        <Trash2 size={14} />
                      </Button>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  )
}
