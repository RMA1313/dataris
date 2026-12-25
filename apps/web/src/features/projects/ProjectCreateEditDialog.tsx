import { useState, type FormEvent } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ChevronDown, ChevronUp } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Dialog } from '../../shared/ui/Dialog'
import { Button } from '../../shared/ui/Button'
import {
  createProjectV2,
  invalidateProjectAndPersonalQueries,
  IS_PROJECT_PREVIEW_BUILD,
  updateProjectV2,
  type ProjectFilterOptionsDTO,
  type ProjectPortfolioItemDTO,
} from './project-api'
import { fetchProjectTemplates, templatesQueryKey } from './planning-api'
import { getLabel, PRIORITY_LABELS, PROJECT_TYPE_LABELS } from './projectLabels'

export interface ProjectCreateEditDialogProps {
  open: boolean
  mode: 'create' | 'edit'
  initialProject?: ProjectPortfolioItemDTO | null
  options: ProjectFilterOptionsDTO
  onClose: () => void
  onSaved?: (project: { id: string; workspaceId: string; name: string }) => void
}

export function ProjectCreateEditDialog(props: ProjectCreateEditDialogProps) {
  if (!props.open) return null
  return (
    <ProjectCreateEditDialogBody
      key={`${props.mode}:${props.initialProject?.id ?? 'new'}`}
      {...props}
    />
  )
}

function ProjectCreateEditDialogBody({
  mode,
  initialProject,
  options,
  onClose,
  onSaved,
}: Omit<ProjectCreateEditDialogProps, 'open'>) {
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const queryClient = useQueryClient()

  const [name, setName] = useState(initialProject?.name ?? '')
  const [workspaceId, setWorkspaceId] = useState(
    initialProject?.workspaceId ?? options.workspaces[0]?.id ?? '',
  )
  const [type, setType] = useState(initialProject?.type ?? 'internal_asset')
  const [showAdvanced, setShowAdvanced] = useState(mode === 'edit')
  const [code, setCode] = useState(initialProject?.code ?? '')
  const [purpose, setPurpose] = useState(initialProject?.purpose ?? '')
  const [description, setDescription] = useState(initialProject?.description ?? '')
  const [managerUserId, setManagerUserId] = useState(initialProject?.managerUserId ?? '')
  const [customerOrgId, setCustomerOrgId] = useState(initialProject?.customerOrgId ?? '')
  const [priority, setPriority] = useState<'low' | 'medium' | 'high' | 'critical'>(
    initialProject?.priority ?? 'medium',
  )
  const [startDate, setStartDate] = useState(
    initialProject?.startDate ? initialProject.startDate.slice(0, 10) : '',
  )
  const [targetEndAt, setTargetEndAt] = useState(
    initialProject?.targetEndAt ? initialProject.targetEndAt.slice(0, 10) : '',
  )
  const [domainsInput, setDomainsInput] = useState(
    initialProject?.dataDomains.join('، ') ?? '',
  )
  const [teamIds, setTeamIds] = useState<string[]>(initialProject?.teamIds ?? [])
  const [memberIds, setMemberIds] = useState<string[]>([])
  const [assetIds, setAssetIds] = useState<string[]>([])
  const [requiresReviewer, setRequiresReviewer] = useState(type === 'customer')
  const [templateId, setTemplateId] = useState('tpl-empty')
  const [isContinuous, setIsContinuous] = useState(false)
  const [cadenceLabel, setCadenceLabel] = useState('ماهانه')
  const [error, setError] = useState<string | null>(null)
  const [confirmDiscard, setConfirmDiscard] = useState(false)

  const templatesQuery = useQuery({
    queryKey: templatesQueryKey(),
    queryFn: fetchProjectTemplates,
    enabled: mode === 'create' && IS_PROJECT_PREVIEW_BUILD,
  })
  const templates = templatesQuery.data?.items ?? []
  const selectedTemplate = templates.find((tpl) => tpl.id === templateId) ?? null

  const isDirty =
    mode === 'create'
      ? Boolean(name.trim() || purpose.trim() || description.trim() || code.trim())
      : name !== (initialProject?.name ?? '') ||
        purpose !== (initialProject?.purpose ?? '') ||
        description !== (initialProject?.description ?? '') ||
        priority !== (initialProject?.priority ?? 'medium') ||
        targetEndAt !== (initialProject?.targetEndAt ? initialProject.targetEndAt.slice(0, 10) : '')

  const mutation = useMutation({
    mutationFn: async () => {
      const payload: Record<string, unknown> = {
        name: name.trim(),
        workspaceId,
        type,
        code: code.trim() || undefined,
        purpose: purpose.trim() || undefined,
        description: description.trim() || undefined,
        managerUserId: managerUserId || undefined,
        customerOrgId: customerOrgId || null,
        priority,
        startDate: startDate ? `${startDate}T00:00:00Z` : null,
        targetEndAt: isContinuous ? null : (targetEndAt ? `${targetEndAt}T00:00:00Z` : null),
        isContinuous,
        cadenceLabel: isContinuous ? cadenceLabel : null,
        dataDomains: domainsInput
          .split(/[,،]/)
          .map((d) => d.trim())
          .filter(Boolean),
        teamIds: teamIds.length > 0 ? teamIds : undefined,
        requiresReviewerForCompletion: requiresReviewer,
      }
      if (mode === 'create') {
        payload.templateId = templateId
        if (memberIds.length > 0) payload.initialMemberIds = memberIds
        if (assetIds.length > 0) payload.assetIds = assetIds
        return createProjectV2(payload)
      }
      return updateProjectV2(initialProject!.id, payload)
    },
    onSuccess: (res) => {
      invalidateProjectAndPersonalQueries(queryClient)
      const wsOut = 'workspaceId' in res && typeof res.workspaceId === 'string' ? res.workspaceId : workspaceId
      onSaved?.({ id: res.id, workspaceId: wsOut, name: res.name })
      onClose()
    },
    onError: (err: unknown) => {
      setError(err instanceof Error ? err.message : isFa ? 'ثبت پروژه انجام نشد.' : 'Could not save project.')
    },
  })

  const handleCloseAttempt = () => {
    if (isDirty && !mutation.isPending && !confirmDiscard) {
      setConfirmDiscard(true)
      return
    }
    onClose()
  }

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (mutation.isPending) return
    setError(null)
    if (!name.trim()) {
      setError(isFa ? 'نام پروژه الزامی است.' : 'Project name is required.')
      return
    }
    if (!workspaceId) {
      setError(isFa ? 'انتخاب فضای کاری الزامی است.' : 'Workspace is required.')
      return
    }
    mutation.mutate()
  }

  const toggleFromArray = (list: string[], id: string, setter: (next: string[]) => void) => {
    setter(list.includes(id) ? list.filter((x) => x !== id) : [...list, id])
  }

  return (
    <Dialog
      open
      onClose={handleCloseAttempt}
      title={
        mode === 'create'
          ? isFa ? 'ایجاد پروژه داده جدید' : 'Create data project'
          : isFa ? 'ویرایش مشخصات پروژه' : 'Edit project settings'
      }
    >
      <form onSubmit={handleSubmit} className="pv2-dialog-form">
        <p className="pv2-muted-note">
          {isFa
            ? 'تنها نام، فضای کاری و نوع پروژه الزامی است. سایر مشخصات را می‌توانید اکنون یا بعداً تکمیل کنید.'
            : 'Only name, workspace, and project type are required. Other details can be filled later.'}
        </p>

        <label className="pv2-field">
          <span>{isFa ? 'نام پروژه *' : 'Project name *'}</span>
          <input
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder={isFa ? 'مثلاً: پایش زنجیره تأمین فولاد' : 'e.g. Steel supply chain monitor'}
            autoFocus
            required
          />
        </label>

        <div className="pv2-field-row">
          <label className="pv2-field">
            <span>{isFa ? 'فضای کاری *' : 'Workspace *'}</span>
            <select
              value={workspaceId}
              disabled={mode === 'edit'}
              onChange={(e) => setWorkspaceId(e.target.value)}
            >
              {options.workspaces.map((ws) => (
                <option key={ws.id} value={ws.id}>{ws.name}</option>
              ))}
            </select>
          </label>

          <label className="pv2-field">
            <span>{isFa ? 'نوع پروژه *' : 'Project type *'}</span>
            <select value={type} onChange={(e) => setType(e.target.value)}>
              {Object.keys(PROJECT_TYPE_LABELS).map((k) => (
                <option key={k} value={k}>{getLabel(PROJECT_TYPE_LABELS, k, i18n.language)}</option>
              ))}
            </select>
          </label>
        </div>

        {mode === 'create' && templates.length > 0 && (
          <div className="pv2-field">
            <label className="pv2-field">
              <span>{isFa ? 'الگوی ساختار (اختیاری — پیش‌فرض: پروژه خالی)' : 'Structure template (optional — default: empty)'}</span>
              <select value={templateId} onChange={(e) => setTemplateId(e.target.value)}>
                {templates.map((tpl) => (
                  <option key={tpl.id} value={tpl.id}>
                    {isFa ? tpl.name : tpl.englishName}
                    {tpl.isCustom ? (isFa ? ' (سفارشی)' : ' (custom)') : ''}
                  </option>
                ))}
              </select>
            </label>
            {selectedTemplate && (
              <p className="pv2-muted-note">
                {selectedTemplate.description}{' '}
                {selectedTemplate.id === 'tpl-empty'
                  ? isFa ? '(بدون فاز یا بسته کاری پیش‌فرض)' : '(no default phases or work packages)'
                  : isFa
                    ? `(${selectedTemplate.phases.length} فاز، ${selectedTemplate.workPackages.length} بسته کاری، ${selectedTemplate.taskDefs.length} فعالیت پیشنهادی، ${selectedTemplate.milestones.length} نقطه عطف)`
                    : `(${selectedTemplate.phases.length} phases, ${selectedTemplate.workPackages.length} WPs, ${selectedTemplate.taskDefs.length} tasks, ${selectedTemplate.milestones.length} milestones)`}
              </p>
            )}
          </div>
        )}

        <label className="pv2-check-item">
          <input
            type="checkbox"
            checked={isContinuous}
            onChange={(e) => setIsContinuous(e.target.checked)}
          />
          <span>{isFa ? 'پروژه نگهداری پیوسته (بدون تاریخ پایان ثابت)' : 'Continuous maintenance project (no fixed end date)'}</span>
        </label>
        {isContinuous && (
          <label className="pv2-field">
            <span>{isFa ? 'دوره تکرار' : 'Cadence'}</span>
            <input type="text" value={cadenceLabel} onChange={(e) => setCadenceLabel(e.target.value)} />
          </label>
        )}

        <button
          type="button"
          className="pv2-disclosure-toggle"
          onClick={() => setShowAdvanced((v) => !v)}
          aria-expanded={showAdvanced}
        >
          {showAdvanced ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
          <span>{isFa ? 'جزئیات تکمیلی (اختیاری)' : 'Additional details (optional)'}</span>
        </button>

        {showAdvanced && (
          <div className="pv2-advanced-section">
            <div className="pv2-field-row">
              <label className="pv2-field">
                <span>{isFa ? 'کد کوتاه' : 'Short code'}</span>
                <input
                  type="text"
                  value={code}
                  onChange={(e) => setCode(e.target.value.toUpperCase().slice(0, 8))}
                  placeholder="IND"
                />
              </label>

              <label className="pv2-field">
                <span>{isFa ? 'اولویت' : 'Priority'}</span>
                <select
                  value={priority}
                  onChange={(e) => setPriority(e.target.value as 'low' | 'medium' | 'high' | 'critical')}
                >
                  {Object.keys(PRIORITY_LABELS).map((k) => (
                    <option key={k} value={k}>{getLabel(PRIORITY_LABELS, k, i18n.language)}</option>
                  ))}
                </select>
              </label>
            </div>

            <label className="pv2-field">
              <span>{isFa ? 'هدف و مسئله اصلی' : 'Objective'}</span>
              <input
                type="text"
                value={purpose}
                onChange={(e) => setPurpose(e.target.value)}
                placeholder={isFa ? 'چرایی و خروجی مورد انتظار پروژه…' : 'Expected outcome of this project…'}
              />
            </label>

            <label className="pv2-field">
              <span>{isFa ? 'توضیحات تکمیلی' : 'Description'}</span>
              <textarea
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </label>

            <div className="pv2-field-row">
              <label className="pv2-field">
                <span>{isFa ? 'مدیر پروژه' : 'Project manager'}</span>
                <select value={managerUserId} onChange={(e) => setManagerUserId(e.target.value)}>
                  <option value="">{isFa ? 'پیش‌فرض (ایجادکننده)' : 'Default (creator)'}</option>
                  {options.users.map((u) => (
                    <option key={u.id} value={u.id}>{u.displayName}</option>
                  ))}
                </select>
              </label>

              <label className="pv2-field">
                <span>{isFa ? 'کارفرمای مرتبط' : 'Customer organization'}</span>
                <select value={customerOrgId} onChange={(e) => setCustomerOrgId(e.target.value)}>
                  <option value="">{isFa ? 'پروژه داخلی (بدون کارفرما)' : 'Internal (no customer)'}</option>
                  {options.customers.map((c) => (
                    <option key={c.id} value={c.id}>{c.name}</option>
                  ))}
                </select>
              </label>
            </div>

            <div className="pv2-field-row">
              <label className="pv2-field">
                <span>{isFa ? 'تاریخ شروع' : 'Start date'}</span>
                <input type="date" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
              </label>

              <label className="pv2-field">
                <span>{isFa ? 'موعد هدف' : 'Target date'}</span>
                <input type="date" value={targetEndAt} onChange={(e) => setTargetEndAt(e.target.value)} />
              </label>
            </div>

            <label className="pv2-field">
              <span>{isFa ? 'حوزه‌های داده (با ویرگول جدا کنید)' : 'Data domains (comma-separated)'}</span>
              <input
                type="text"
                value={domainsInput}
                onChange={(e) => setDomainsInput(e.target.value)}
                placeholder={isFa ? 'انرژی، جغرافیا، سری زمانی' : 'Energy, Geospatial'}
              />
            </label>

            <div className="pv2-field">
              <span>{isFa ? 'تیم‌های مشارکت‌کننده' : 'Participating teams'}</span>
              <div className="pv2-check-grid">
                {options.teams.map((tm) => (
                  <label key={tm.id} className="pv2-check-item">
                    <input
                      type="checkbox"
                      checked={teamIds.includes(tm.id)}
                      onChange={() => toggleFromArray(teamIds, tm.id, setTeamIds)}
                    />
                    <span>{tm.name}</span>
                  </label>
                ))}
              </div>
            </div>

            {mode === 'create' && (
              <>
                <div className="pv2-field">
                  <span>{isFa ? 'اعضای اولیه مجاز' : 'Initial members'}</span>
                  <div className="pv2-check-grid">
                    {options.users.slice(0, 8).map((u) => (
                      <label key={u.id} className="pv2-check-item">
                        <input
                          type="checkbox"
                          checked={memberIds.includes(u.id)}
                          onChange={() => toggleFromArray(memberIds, u.id, setMemberIds)}
                        />
                        <span>{u.displayName}</span>
                      </label>
                    ))}
                  </div>
                </div>

                {options.assets.length > 0 && (
                  <div className="pv2-field">
                    <span>{isFa ? 'ارجاع به دارایی‌های موجود (بدون کپی یا ایجاد خودکار)' : 'Link existing assets (no copy/create)'}</span>
                    <div className="pv2-check-grid">
                      {options.assets.slice(0, 6).map((a) => (
                        <label key={a.id} className="pv2-check-item">
                          <input
                            type="checkbox"
                            checked={assetIds.includes(a.id)}
                            onChange={() => toggleFromArray(assetIds, a.id, setAssetIds)}
                          />
                          <span>{a.title}</span>
                        </label>
                      ))}
                    </div>
                  </div>
                )}
              </>
            )}

            <label className="pv2-check-item">
              <input
                type="checkbox"
                checked={requiresReviewer}
                onChange={(e) => setRequiresReviewer(e.target.checked)}
              />
              <span>{isFa ? 'تکمیل فعالیت‌ها نیازمند بازبینی مستقل باشد' : 'Require independent review before completion'}</span>
            </label>
          </div>
        )}

        {error && <p className="pv2-inline-error" role="alert">{error}</p>}

        {confirmDiscard && (
          <div className="pv2-discard-banner">
            <span>{isFa ? 'تغییرات ذخیره نشده‌اند. بستن فرم؟' : 'Unsaved changes will be lost. Close anyway?'}</span>
            <div className="pv2-inline-actions">
              <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmDiscard(false)}>
                {isFa ? 'ادامه ویرایش' : 'Keep editing'}
              </Button>
              <Button type="button" variant="destructive" size="sm" onClick={onClose}>
                {isFa ? 'بستن بدون ذخیره' : 'Discard'}
              </Button>
            </div>
          </div>
        )}

        <div className="pv2-dialog-actions">
          <Button type="button" variant="ghost" onClick={handleCloseAttempt}>
            {isFa ? 'انصراف' : 'Cancel'}
          </Button>
          <Button type="submit" variant="default" disabled={mutation.isPending}>
            {mutation.isPending
              ? isFa ? 'در حال ثبت…' : 'Saving…'
              : mode === 'create'
                ? isFa ? 'ایجاد پروژه' : 'Create project'
                : isFa ? 'ذخیره تغییرات' : 'Save changes'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}
