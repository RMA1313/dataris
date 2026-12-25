import { useState, type FormEvent } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  ChevronLeft,
  ChevronRight,
  Link2,
  Plus,
  Trash2,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../../shared/ui/Button'
import { formatCount } from '../../shared/format'
import {
  addProjectTaskRef,
  invalidateProjectAndPersonalQueries,
  removeProjectTaskRef,
  transitionProjectTask,
  updateProjectTask,
  type ProjectFilterOptionsDTO,
  type ProjectTaskDTO,
} from './project-api'
import {
  DATA_TASK_TYPE_LABELS,
  ENTITY_KIND_LABELS,
  getLabel,
  RELATION_KIND_LABELS,
  TASK_STATUS_LABELS,
} from './projectLabels'

export interface ProjectInspectorContext {
  task: ProjectTaskDTO
  subtasks: ProjectTaskDTO[]
  eligibleOptions: ProjectFilterOptionsDTO
  onPrev?: () => void
  onNext?: () => void
  onSelectSubtask?: (id: string) => void
  statusLabel: string
}

export function ProjectTaskDetailsSection({
  ctx,
  onToast,
}: {
  ctx: ProjectInspectorContext
  onToast?: (msg: string) => void
}) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const queryClient = useQueryClient()
  const { task, subtasks, eligibleOptions } = ctx

  const [titleDraft, setTitleDraft] = useState(task.title)
  const [estimateDraft, setEstimateDraft] = useState(
    task.estimatedHours === null ? '' : String(task.estimatedHours),
  )
  const [newCriterion, setNewCriterion] = useState('')
  const [refKind, setRefKind] = useState<'asset_version' | 'source' | 'product' | 'quality_issue'>('asset_version')
  const [refRelation, setRefRelation] = useState<'input' | 'output' | 'reference' | 'evidence' | 'dependency'>('reference')
  const [refEntityId, setRefEntityId] = useState('')
  const [cancelNote, setCancelNote] = useState('')
  const [showCancelForm, setShowCancelForm] = useState(false)
  const [localError, setLocalError] = useState<string | null>(null)

  const refresh = () => {
    invalidateProjectAndPersonalQueries(queryClient)
    setLocalError(null)
  }

  const patchMut = useMutation({
    mutationFn: (payload: Record<string, unknown>) => updateProjectTask(task.id, payload),
    onSuccess: () => {
      refresh()
      onToast?.(isFa ? 'جزئیات فعالیت ذخیره شد.' : 'Task details saved.')
    },
    onError: (err: unknown) => setLocalError(err instanceof Error ? err.message : 'Error'),
  })

  const transMut = useMutation({
    mutationFn: (payload: { status: string; note?: string }) => transitionProjectTask(task.id, payload),
    onSuccess: () => {
      setShowCancelForm(false)
      setCancelNote('')
      refresh()
      onToast?.(isFa ? 'وضعیت فعالیت تغییر کرد.' : 'Task status updated.')
    },
    onError: (err: unknown) => setLocalError(err instanceof Error ? err.message : 'Error'),
  })

  const addRefMut = useMutation({
    mutationFn: (payload: Record<string, unknown>) => addProjectTaskRef(task.id, payload),
    onSuccess: () => {
      setRefEntityId('')
      refresh()
      onToast?.(isFa ? 'ارجاع داده افزوده شد.' : 'Reference linked.')
    },
    onError: (err: unknown) => setLocalError(err instanceof Error ? err.message : 'Error'),
  })

  const delRefMut = useMutation({
    mutationFn: (refId: string) => removeProjectTaskRef(task.id, refId),
    onSuccess: refresh,
    onError: (err: unknown) => setLocalError(err instanceof Error ? err.message : 'Error'),
  })

  const toggleCriterion = (id: string) => {
    const next = task.criteria.map((c) => (c.id === id ? { ...c, done: !c.done } : c))
    patchMut.mutate({ criteria: next })
  }

  const handleAddCriterion = (e: FormEvent) => {
    e.preventDefault()
    if (!newCriterion.trim()) return
    const next = [
      ...task.criteria,
      { id: `crt-${Date.now()}`, label: newCriterion.trim(), done: false, mandatory: true },
    ]
    patchMut.mutate({ criteria: next })
    setNewCriterion('')
  }

  const handleAddRef = (e: FormEvent) => {
    e.preventDefault()
    if (!refEntityId) return
    let label = refEntityId
    let pinnedVersionLabel: string | null = null
    if (refKind === 'asset_version') {
      const a = eligibleOptions.assets.find((x) => (x.latestVersionId ?? x.id) === refEntityId)
      label = a?.title ?? refEntityId
      pinnedVersionLabel = a?.latestVersionLabel ?? null
    } else if (refKind === 'source') {
      label = eligibleOptions.sources?.find((x) => x.id === refEntityId)?.name ?? refEntityId
    } else if (refKind === 'product') {
      label = eligibleOptions.products?.find((x) => x.id === refEntityId)?.name ?? refEntityId
    } else if (refKind === 'quality_issue') {
      label = eligibleOptions.qualityIssues?.find((x) => x.id === refEntityId)?.summary ?? refEntityId
    }
    addRefMut.mutate({
      entityKind: refKind,
      entityId: refEntityId,
      relationKind: refRelation,
      label,
      pinnedVersionLabel,
    })
  }

  const refOptions =
    refKind === 'asset_version'
      ? eligibleOptions.assets.map((a) => ({
          id: a.latestVersionId ?? a.id,
          label: `${a.title}${a.latestVersionLabel ? ` (${a.latestVersionLabel})` : ''}`,
        }))
      : refKind === 'source'
        ? (eligibleOptions.sources ?? []).map((s) => ({ id: s.id, label: s.name }))
        : refKind === 'product'
          ? (eligibleOptions.products ?? []).map((p) => ({ id: p.id, label: p.name }))
          : (eligibleOptions.qualityIssues ?? []).map((q) => ({ id: q.id, label: q.summary }))

  return (
    <div className="pv2-inspector-ext">
      <div className="pv2-inspector-nav">
        <span className="pv2-code">{task.code}</span>
        <span className="pv2-subtext">{getLabel(DATA_TASK_TYPE_LABELS, task.taskType, i18n.language)}</span>
        <div className="pv2-inline-actions">
          {ctx.onPrev && (
            <button type="button" className="pv2-icon-btn" onClick={ctx.onPrev} title={isFa ? 'فعالیت قبلی' : 'Previous'}>
              {isFa ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
            </button>
          )}
          {ctx.onNext && (
            <button type="button" className="pv2-icon-btn" onClick={ctx.onNext} title={isFa ? 'فعالیت بعدی' : 'Next'}>
              {isFa ? <ChevronLeft size={14} /> : <ChevronRight size={14} />}
            </button>
          )}
        </div>
      </div>

      {task.canEdit && (
        <div className="pv2-ext-block">
          <label className="pv2-field">
            <span>{isFa ? 'عنوان فعالیت' : 'Task title'}</span>
            <div className="pv2-inline-actions">
              <input
                type="text"
                value={titleDraft}
                onChange={(e) => setTitleDraft(e.target.value)}
              />
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={patchMut.isPending || !titleDraft.trim() || titleDraft === task.title}
                onClick={() => patchMut.mutate({ title: titleDraft.trim() })}
              >
                {isFa ? 'ذخیره' : 'Save'}
              </Button>
            </div>
          </label>

          <label className="pv2-field">
            <span>{isFa ? 'برآورد زمان (ساعت — خالی = نامشخص)' : 'Estimate (hours — blank = unknown)'}</span>
            <div className="pv2-inline-actions">
              <input
                type="number"
                min={0}
                value={estimateDraft}
                onChange={(e) => setEstimateDraft(e.target.value)}
                placeholder={isFa ? 'نامشخص' : 'Unknown'}
              />
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={patchMut.isPending}
                onClick={() =>
                  patchMut.mutate({
                    estimatedHours: estimateDraft === '' ? null : Number(estimateDraft),
                  })
                }
              >
                {isFa ? 'ثبت' : 'Set'}
              </Button>
            </div>
          </label>
        </div>
      )}

      {task.isExecutionDriven && (
        <p className="pv2-info-banner">
          {isFa ? 'این فعالیت وابسته به اجرای خودکار خط پردازش است و به‌صورت دستی تکمیل نمی‌شود.' : 'Execution-driven task; cannot be manually marked completed.'}
        </p>
      )}
      {task.linkedQualityIssueOpen && (
        <p className="pv2-inline-error">
          {isFa ? 'یک اشکال کیفیت باز به این فعالیت متصل است و تا رفع آن تکمیل مجاز نیست.' : 'An open quality issue blocks completion.'}
        </p>
      )}
      {task.cancellationReason && (
        <p className="pv2-subtext">{isFa ? `دلیل لغو: ${task.cancellationReason}` : `Cancelled: ${task.cancellationReason}`}</p>
      )}

      {/* Acceptance Criteria Checklist */}
      <div className="pv2-ext-block">
        <h4 className="pv2-ext-title">{isFa ? 'معیارهای پذیرش' : 'Acceptance criteria'}</h4>
        <ul className="pv2-clean-list">
          {task.criteria.map((c) => (
            <li key={c.id} className="pv2-check-item">
              <input
                type="checkbox"
                checked={c.done}
                disabled={!task.canEdit}
                onChange={() => toggleCriterion(c.id)}
              />
              <span className={c.done ? 'pv2-strike' : undefined}>
                {c.label} {c.mandatory ? (isFa ? '(الزامی)' : '(required)') : ''}
              </span>
            </li>
          ))}
        </ul>
        {task.canEdit && (
          <form onSubmit={handleAddCriterion} className="pv2-inline-create">
            <input
              type="text"
              value={newCriterion}
              onChange={(e) => setNewCriterion(e.target.value)}
              placeholder={isFa ? 'افزودن معیار جدید…' : 'Add criterion…'}
            />
            <Button type="submit" variant="ghost" size="sm" disabled={!newCriterion.trim()}>
              <Plus size={14} />
            </Button>
          </form>
        )}
      </div>

      {/* Subtasks */}
      {subtasks.length > 0 && (
        <div className="pv2-ext-block">
          <h4 className="pv2-ext-title">
            {isFa ? 'زیرفعالیت‌ها' : 'Subtasks'} ({formatCount(task.completedSubtaskCount, i18n.language)}/{formatCount(subtasks.length, i18n.language)})
          </h4>
          <ul className="pv2-clean-list">
            {subtasks.map((sub) => (
              <li key={sub.id}>
                <button
                  type="button"
                  className="pv2-task-row-btn"
                  onClick={() => ctx.onSelectSubtask?.(sub.id)}
                >
                  <span className="pv2-code">{sub.code}</span>
                  <span>{sub.title}</span>
                </button>
                <span className="pv2-subtext">{getLabel(TASK_STATUS_LABELS, sub.status, i18n.language)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Typed Data & Version References */}
      <div className="pv2-ext-block">
        <h4 className="pv2-ext-title">
          <Link2 size={14} /> {isFa ? 'ارجاعات داده‌ای و نسخه‌های قفل‌شده' : 'Typed data & pinned version references'}
        </h4>
        {task.entityRefs.length === 0 ? (
          <p className="pv2-subtext">{isFa ? 'ارجاعی ثبت نشده است.' : 'No linked entities yet.'}</p>
        ) : (
          <ul className="pv2-clean-list">
            {task.entityRefs.map((ref) => (
              <li key={ref.id} className="pv2-ref-item">
                <div>
                  <strong>{ref.label}</strong>
                  <div className="pv2-subtext">
                    {getLabel(RELATION_KIND_LABELS, ref.relationKind, i18n.language)} · {getLabel(ENTITY_KIND_LABELS, ref.entityKind, i18n.language)}
                    {ref.pinnedVersionLabel ? ` · ${isFa ? 'نسخه قفل‌شده' : 'Pinned'}: ${ref.pinnedVersionLabel}` : ''}
                  </div>
                </div>
                {task.canEdit && (
                  <button
                    type="button"
                    className="pv2-icon-btn"
                    onClick={() => delRefMut.mutate(ref.id)}
                    aria-label={isFa ? 'حذف ارجاع' : 'Remove reference'}
                  >
                    <Trash2 size={13} />
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
        {task.canEdit && (
          <form onSubmit={handleAddRef} className="pv2-ref-form">
            <div className="pv2-field-row">
              <select value={refKind} onChange={(e) => { setRefKind(e.target.value as typeof refKind); setRefEntityId('') }}>
                <option value="asset_version">{isFa ? 'نسخه دارایی (قفل‌شده)' : 'Asset version (pinned)'}</option>
                <option value="source">{isFa ? 'منبع داده' : 'Source'}</option>
                <option value="product">{isFa ? 'محصول داده' : 'Product'}</option>
                <option value="quality_issue">{isFa ? 'اشکال کیفیت' : 'Quality issue'}</option>
              </select>
              <select value={refRelation} onChange={(e) => setRefRelation(e.target.value as typeof refRelation)}>
                {Object.keys(RELATION_KIND_LABELS).map((k) => (
                  <option key={k} value={k}>{getLabel(RELATION_KIND_LABELS, k, i18n.language)}</option>
                ))}
              </select>
            </div>
            <div className="pv2-inline-actions">
              <select value={refEntityId} onChange={(e) => setRefEntityId(e.target.value)}>
                <option value="">{isFa ? 'انتخاب موجودیت موجود…' : 'Select existing entity…'}</option>
                {refOptions.map((opt) => (
                  <option key={opt.id} value={opt.id}>{opt.label}</option>
                ))}
              </select>
              <Button type="submit" variant="secondary" size="sm" disabled={!refEntityId || addRefMut.isPending}>
                {isFa ? 'اتصال' : 'Link'}
              </Button>
            </div>
          </form>
        )}
      </div>

      {/* Cancel / Reopen Controls */}
      {task.canEdit && (
        <div className="pv2-ext-block pv2-inline-actions">
          {task.status === 'completed' && (
            <Button type="button" variant="secondary" size="sm" onClick={() => transMut.mutate({ status: 'in_progress' })}>
              {isFa ? 'بازگشایی فعالیت' : 'Reopen task'}
            </Button>
          )}
          {task.status === 'cancelled' && (
            <Button type="button" variant="secondary" size="sm" onClick={() => transMut.mutate({ status: 'backlog' })}>
              {isFa ? 'بازیابی به صف انتظار' : 'Restore to backlog'}
            </Button>
          )}
          {task.status !== 'completed' && task.status !== 'cancelled' && !showCancelForm && (
            <Button type="button" variant="ghost" size="sm" onClick={() => setShowCancelForm(true)}>
              {isFa ? 'لغو فعالیت…' : 'Cancel task…'}
            </Button>
          )}
        </div>
      )}

      {showCancelForm && (
        <form
          className="pv2-quick-bar"
          onSubmit={(e) => {
            e.preventDefault()
            transMut.mutate({ status: 'cancelled', note: cancelNote })
          }}
        >
          <input
            type="text"
            value={cancelNote}
            onChange={(e) => setCancelNote(e.target.value)}
            placeholder={isFa ? 'دلیل لغو فعالیت…' : 'Cancellation reason…'}
            required
          />
          <Button type="submit" variant="destructive" size="sm">{isFa ? 'تأیید لغو' : 'Confirm'}</Button>
          <Button type="button" variant="ghost" size="sm" onClick={() => setShowCancelForm(false)}>{isFa ? 'انصراف' : 'Back'}</Button>
        </form>
      )}

      {localError && <p className="pv2-inline-error" role="alert">{localError}</p>}
    </div>
  )
}
