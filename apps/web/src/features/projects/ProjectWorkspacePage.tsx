import { lazy, Suspense, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import {
  AlertTriangle,
  ArrowRight,
  Database,
  Edit3,
  HardDrive,
  ListChecks,
  Package,
  ShieldCheck,
  Workflow,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { isPreviewMode } from '../../shared/runtime'
import { useIdentity } from '../identity/identity-context'
import { formatCount } from '../../shared/format'
import { formatDateForCalendar } from '../../shared/calendar/jalali'
import { PageContainer } from '../../shared/ui/PageContainer'
import { Button } from '../../shared/ui/Button'
import { SectionTabs } from '../../shared/ui/SectionTabs'
import { LoadingPlates, UnavailableState } from '../../shared/ui/StateViews'
import { Toast } from '../../shared/ui/Toast'
import { ProjectPage as ConnectedProjectPage } from './WorkspacePages'
import { WorkItemInspector } from '../personal/WorkItemInspector'
import type { UnifiedWorkItemDTO } from '../personal/personal-api'
import {
  fetchProjectHistory,
  fetchProjectMembers,
  fetchProjectSnapshot,
  fetchProjectTasks,
  fetchProjectWbs,
  IS_PROJECT_PREVIEW_BUILD,
  projectV2QueryKey,
  type ProjectTaskDTO,
} from './project-api'
import {
  ACCEPTANCE_STATUS_LABELS,
  EXECUTION_STATUS_LABELS,
  getLabel,
  PROJECT_TYPE_LABELS,
  SCHEDULE_STATUS_LABELS,
  TASK_STATUS_LABELS,
} from './projectLabels'
import { ProjectListView } from './ProjectListView'
import { ProjectKanbanView } from './ProjectKanbanView'
import { ProjectWbsView } from './ProjectWbsView'
import { ProjectMembersView } from './ProjectMembersView'
import { ProjectHistoryView } from './ProjectHistoryView'
import { ProjectCreateEditDialog } from './ProjectCreateEditDialog'
import { fetchPlanningBundle, planningQueryKey } from './planning-api'

const LazyProjectTimelineView = lazy(() =>
  import('./ProjectTimelineView').then((m) => ({ default: m.ProjectTimelineView })),
)
const LazyProjectCalendarView = lazy(() =>
  import('./ProjectCalendarView').then((m) => ({ default: m.ProjectCalendarView })),
)
const LazyProjectDependenciesView = lazy(() =>
  import('./ProjectDependenciesView').then((m) => ({ default: m.ProjectDependenciesView })),
)
const LazyProjectResourcesView = lazy(() =>
  import('./ProjectResourcesView').then((m) => ({ default: m.ProjectResourcesView })),
)
const LazyProjectExceptionsView = lazy(() =>
  import('./ProjectExceptionsView').then((m) => ({ default: m.ProjectExceptionsView })),
)
const LazyProjectDataLinksView = lazy(() =>
  import('./ProjectDataLinksView').then((m) => ({ default: m.ProjectDataLinksView })),
)
const LazyProjectDeliverablesView = lazy(() =>
  import('./ProjectDeliverablesView').then((m) => ({ default: m.ProjectDeliverablesView })),
)
const LazyProjectControlView = lazy(() =>
  import('./ProjectControlView').then((m) => ({ default: m.ProjectControlView })),
)
const LazyProjectControlDimensions = lazy(() =>
  import('./ProjectControlView').then((m) => ({ default: m.ProjectControlDimensions })),
)

type WorkspaceTab = 'overview' | 'activities' | 'planning' | 'data' | 'deliverables' | 'members' | 'more'
type ActivitiesSub = 'list' | 'board' | 'wbs'
type PlanningSub = 'timeline' | 'calendar' | 'dependencies' | 'resources'
type MoreSub = 'exceptions' | 'changes' | 'history' | 'lifecycle' | 'settings'

function resolveTabAndSub(rawTab: string | null, rawSub: string | null): {
  tab: WorkspaceTab
  activitiesSub: ActivitiesSub
  planningSub: PlanningSub
  moreSub: MoreSub
} {
  if (rawTab === 'tasks') return { tab: 'activities', activitiesSub: 'list', planningSub: 'timeline', moreSub: 'exceptions' }
  if (rawTab === 'board') return { tab: 'activities', activitiesSub: 'board', planningSub: 'timeline', moreSub: 'exceptions' }
  if (rawTab === 'wbs') return { tab: 'activities', activitiesSub: 'wbs', planningSub: 'timeline', moreSub: 'exceptions' }
  if (rawTab === 'history') return { tab: 'more', activitiesSub: 'list', planningSub: 'timeline', moreSub: 'history' }
  if (rawTab === 'settings') return { tab: 'more', activitiesSub: 'list', planningSub: 'timeline', moreSub: 'settings' }

  const validTabs: WorkspaceTab[] = ['overview', 'activities', 'planning', 'data', 'deliverables', 'members', 'more']
  const tab: WorkspaceTab = validTabs.includes(rawTab as WorkspaceTab) ? (rawTab as WorkspaceTab) : 'overview'
  const activitiesSub: ActivitiesSub =
    rawSub === 'board' || rawSub === 'wbs' ? rawSub : 'list'
  const planningSub: PlanningSub =
    rawSub === 'calendar' || rawSub === 'dependencies' || rawSub === 'resources' ? rawSub : 'timeline'
  const moreSub: MoreSub =
    rawSub === 'changes' || rawSub === 'history' || rawSub === 'lifecycle' || rawSub === 'settings'
      ? rawSub
      : 'exceptions'

  return { tab, activitiesSub, planningSub, moreSub }
}

export function ProjectWorkspacePage() {
  if (!IS_PROJECT_PREVIEW_BUILD || !isPreviewMode()) {
    return <ConnectedProjectPage />
  }
  return <PreviewProjectWorkspace />
}

function toUnifiedWorkItem(task: ProjectTaskDTO, workspaceName: string): UnifiedWorkItemDTO {
  return {
    id: `task:${task.id}`,
    originKind: 'task',
    originId: task.id,
    workType: task.taskType,
    title: task.title,
    description: task.description,
    status: task.status,
    priority: task.priority,
    group: task.status === 'completed' ? 'completed' : task.blockerState === 'open' ? 'blocked' : task.status === 'in_review' ? 'awaiting_review' : task.isOverdue ? 'overdue' : 'in_progress',
    projectId: task.projectId,
    projectName: task.projectName,
    workspaceId: task.workspaceId,
    workspaceName,
    teamIds: task.teamId ? [task.teamId] : [],
    assigneeIds: task.assigneeIds,
    assigneeNames: task.assigneeNames,
    reviewerUserId: task.reviewerUserId,
    reviewerName: task.reviewerName,
    dueAt: task.dueAt,
    isDateOnly: true,
    blockerState: task.blockerState,
    blockerNote: task.blockerNote,
    blockerResponseNote: task.blockerResponseNote,
    correctionNote: null,
    acceptanceCriteria: task.criteria.map((c) => c.label),
    requiresEvidence: task.requiresEvidence,
    evidenceNote: task.evidenceNote,
    relatedAssetIds: task.entityRefs.filter((r) => r.entityKind === 'asset' || r.entityKind === 'asset_version').map((r) => r.entityId),
    relatedAssetNames: task.entityRefs.filter((r) => r.entityKind === 'asset' || r.entityKind === 'asset_version').map((r) => r.label),
    relatedSourceId: task.entityRefs.find((r) => r.entityKind === 'source')?.entityId ?? null,
    relatedSourceName: task.entityRefs.find((r) => r.entityKind === 'source')?.label ?? null,
    dependencies: [],
    targetRoute: `/workspaces/${task.workspaceId}/projects/${task.projectId}?task=${encodeURIComponent(task.id)}`,
    canStart: task.canEdit && (task.status === 'backlog' || task.status === 'ready'),
    canSubmitReview: task.canEdit && task.status === 'in_progress',
    canRequestCorrection: task.canEdit && task.status === 'in_review',
    canComplete: task.canEdit && task.status !== 'completed' && task.status !== 'cancelled',
    canReportBlocker: task.canEdit && task.status !== 'blocked' && task.status !== 'completed' && task.status !== 'cancelled',
    canResolveBlocker: task.canEdit && task.status === 'blocked',
    canReassign: task.canEdit,
    canEditDeadline: task.canEdit,
    decisionId: null,
    createdAt: task.createdAt,
  }
}

function PreviewProjectWorkspace() {
  const { workspaceId = '', projectId = '' } = useParams()
  const { i18n } = useTranslation()
  const isFa = !i18n.language.startsWith('en')
  const cal = isFa ? 'jalali' : 'gregorian'
  const { user } = useIdentity()

  const [params, setParams] = useSearchParams()
  const { tab: activeTab, activitiesSub, planningSub, moreSub } = resolveTabAndSub(
    params.get('tab'),
    params.get('sub'),
  )
  const inspectedId = params.get('task')
  const [showEditDialog, setShowEditDialog] = useState(false)
  const [resourceWindowDays, setResourceWindowDays] = useState(7)
  const [toast, setToast] = useState<string | null>(null)

  const snapQuery = useQuery({
    queryKey: projectV2QueryKey('snapshot', projectId),
    queryFn: () => fetchProjectSnapshot(projectId),
    enabled: Boolean(projectId),
  })

  const tasksQuery = useQuery({
    queryKey: projectV2QueryKey('tasks', projectId),
    queryFn: () => fetchProjectTasks(projectId),
    enabled: Boolean(projectId),
  })

  const wbsQuery = useQuery({
    queryKey: projectV2QueryKey('wbs', projectId),
    queryFn: () => fetchProjectWbs(projectId),
    enabled: Boolean(projectId) && activeTab === 'activities' && (activitiesSub === 'wbs' || activitiesSub === 'list'),
  })

  const membersQuery = useQuery({
    queryKey: projectV2QueryKey('members', projectId),
    queryFn: () => fetchProjectMembers(projectId),
    enabled: Boolean(projectId) && activeTab === 'members',
  })

  const historyQuery = useQuery({
    queryKey: projectV2QueryKey('history', projectId),
    queryFn: () => fetchProjectHistory(projectId),
    enabled: Boolean(projectId) && activeTab === 'more' && moreSub === 'history',
  })

  const planningQuery = useQuery({
    queryKey: planningQueryKey(projectId, resourceWindowDays),
    queryFn: () => fetchPlanningBundle(projectId, resourceWindowDays),
    enabled:
      Boolean(projectId) &&
      (activeTab === 'overview' ||
        activeTab === 'planning' ||
        activeTab === 'data' ||
        activeTab === 'deliverables' ||
        activeTab === 'more'),
  })

  const setTab = (tab: WorkspaceTab, sub?: string) => {
    const next = new URLSearchParams(params)
    next.set('tab', tab)
    if (sub) next.set('sub', sub)
    else next.delete('sub')
    setParams(next, { replace: true })
  }

  const openTask = (taskId: string | null) => {
    const next = new URLSearchParams(params)
    if (taskId) next.set('task', taskId)
    else next.delete('task')
    setParams(next, { replace: true })
  }

  const tasks = useMemo(() => tasksQuery.data?.items ?? [], [tasksQuery.data])
  const inspectedTask = useMemo(
    () => (inspectedId ? tasks.find((t) => t.id === inspectedId) ?? null : null),
    [tasks, inspectedId],
  )
  const inspectedIndex = useMemo(
    () => (inspectedId ? tasks.findIndex((t) => t.id === inspectedId) : -1),
    [tasks, inspectedId],
  )

  if (snapQuery.isLoading) {
    return (
      <PageContainer family="detail">
        <LoadingPlates count={4} />
      </PageContainer>
    )
  }

  if (snapQuery.isError || !snapQuery.data) {
    return (
      <PageContainer family="detail">
        <UnavailableState
          title={isFa ? 'پروژه در دسترس نیست' : 'Project unavailable'}
          description={isFa ? 'این پروژه یافت نشد یا دسترسی به آن مجاز نیست.' : 'This project could not be found or you lack access.'}
        />
      </PageContainer>
    )
  }

  const snap = snapQuery.data
  const { project, fiveStates, counts, eligibleOptions } = snap
  const tabs: Array<{ key: WorkspaceTab; label: string }> = [
    { key: 'overview', label: isFa ? 'نمای کلی' : 'Overview' },
    { key: 'activities', label: isFa ? 'فعالیت‌ها' : 'Activities' },
    { key: 'planning', label: isFa ? 'برنامه‌ریزی' : 'Planning' },
    { key: 'data', label: isFa ? 'داده‌ها' : 'Data' },
    { key: 'deliverables', label: isFa ? 'خروجی‌ها' : 'Deliverables' },
    { key: 'members', label: isFa ? 'اعضا' : 'Members' },
    { key: 'more', label: isFa ? 'بیشتر' : 'More' },
  ]
  const planningBundle = planningQuery.data ?? null

  const baseProjectPath = `/workspaces/${workspaceId || project.workspaceId}/projects/${project.id}`

  return (
    <PageContainer family="detail">
      <header className="pv2-proj-head">
        <div className="pv2-proj-head-main">
          <div className="pv2-proj-crumb">
            <Link to="/projects" className="pv2-back-link">
              <ArrowRight size={14} />
              <span>{isFa ? 'پروژه‌ها' : 'Projects'}</span>
            </Link>
            <span>/</span>
            <span className="pv2-muted-inline">{project.workspaceName}</span>
            <span>/</span>
            <span className="pv2-code">{project.code}</span>
          </div>
          <h1 className="pv2-proj-title">{project.name}</h1>
          <div className="pv2-proj-meta-line">
            <span>{getLabel(PROJECT_TYPE_LABELS, project.type, i18n.language)}</span>
            <span>·</span>
            <span>{getLabel(EXECUTION_STATUS_LABELS, fiveStates.execution, i18n.language)}</span>
            <span>·</span>
            <span className={`pv2-state-${fiveStates.schedule}`}>{getLabel(SCHEDULE_STATUS_LABELS, fiveStates.schedule, i18n.language)}</span>
            <span>·</span>
            <span>{isFa ? `مدیر: ${project.managerName}` : `Manager: ${project.managerName}`}</span>
            {project.customerOrgName && (
              <>
                <span>·</span>
                <span>{project.customerOrgName}</span>
              </>
            )}
          </div>
        </div>
        {project.canEdit && (
          <Button type="button" variant="secondary" size="sm" onClick={() => setShowEditDialog(true)}>
            <Edit3 size={14} />
            <span>{isFa ? 'ویرایش پروژه' : 'Edit project'}</span>
          </Button>
        )}
      </header>

      <SectionTabs
        items={tabs.map((item) => ({ id: item.key, label: item.label }))}
        activeId={activeTab}
        onChange={(id) => setTab(id as WorkspaceTab)}
        ariaLabel={isFa ? 'بخش‌های پروژه' : 'Project sections'}
      />

      {activeTab === 'overview' && (
        <>
          {planningBundle && (
            <Suspense fallback={null}>
              <LazyProjectControlDimensions bundle={planningBundle} />
            </Suspense>
          )}
          <div className="pv2-overview-grid">
            <div className="pv2-overview-primary">
              <section className="pv2-section">
                <h2 className="pv2-section-title">{isFa ? 'هدف و خروجی مورد انتظار' : 'Objective & expected output'}</h2>
                <p className="pv2-body-lead">{project.purpose || project.description}</p>
                {fiveStates.availableOutput.summary && (
                  <p className="pv2-subtext">{isFa ? `خروجی کلیدی: ${fiveStates.availableOutput.summary}` : `Key output: ${fiveStates.availableOutput.summary}`}</p>
                )}
                <p className="pv2-transparent-count">
                  {isFa
                    ? `${formatCount(counts.completedTasks, i18n.language)} فعالیت از ${formatCount(counts.totalTasks, i18n.language)} فعالیت تکمیل شده‌اند`
                    : `${counts.completedTasks} of ${counts.totalTasks} tasks completed`}
                  {counts.overdueTasks > 0
                    ? isFa
                      ? ` · ${formatCount(counts.overdueTasks, i18n.language)} فعالیت دارای تأخیر`
                      : ` · ${counts.overdueTasks} overdue`
                    : ''}
                </p>
              </section>

              <section className="pv2-section">
                <div className="pv2-section-head">
                  <h2 className="pv2-section-title">{isFa ? 'کارهای جاری' : 'Active work'}</h2>
                  <button type="button" className="pv2-text-link" onClick={() => setTab('activities', 'list')}>
                    {isFa ? 'مشاهده همه فعالیت‌ها' : 'View all'}
                  </button>
                </div>
              {snap.currentFocus.length === 0 ? (
                <p className="pv2-subtext">{isFa ? 'فعالیتی در حال اجرا نیست.' : 'No active work.'}</p>
              ) : (
                <ul className="pv2-clean-list">
                  {snap.currentFocus.map((t) => (
                    <li key={t.id}>
                      <button type="button" className="pv2-task-row-btn" onClick={() => openTask(t.id)}>
                        <span className="pv2-code">{t.code}</span>
                        <span>{t.title}</span>
                      </button>
                      <span className="pv2-subtext">{t.assigneeNames[0] ?? '—'}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="pv2-section">
              <h2 className="pv2-section-title">
                <AlertTriangle size={15} className={snap.criticalBlockers.length > 0 ? 'pv2-attn-text' : undefined} />{' '}
                {isFa ? 'مسدودیت‌های بحرانی' : 'Critical blockers'}
              </h2>
              {snap.criticalBlockers.length === 0 ? (
                <p className="pv2-subtext">{isFa ? 'مسدودیت بازی گزارش نشده است.' : 'No open blockers.'}</p>
              ) : (
                <ul className="pv2-clean-list">
                  {snap.criticalBlockers.map((t) => (
                    <li key={t.id}>
                      <button type="button" className="pv2-task-row-btn" onClick={() => openTask(t.id)}>
                        <span className="pv2-code">{t.code}</span>
                        <span>{t.title}</span>
                      </button>
                      <span className="pv2-attn-text">{t.blockerNote ?? (isFa ? 'نیازمند بررسی' : 'Needs action')}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="pv2-section">
              <h2 className="pv2-section-title">{isFa ? 'در انتظار بازبینی و تعهدات نزدیک' : 'Awaiting review & upcoming'}</h2>
              <ul className="pv2-clean-list">
                {snap.awaitingReview.map((t) => (
                  <li key={`rev-${t.id}`}>
                    <button type="button" className="pv2-task-row-btn" onClick={() => openTask(t.id)}>
                      <span className="pv2-code">{t.code}</span>
                      <span>{t.title}</span>
                    </button>
                    <span className="pv2-subtext">{isFa ? 'بازبینی' : 'Review'}</span>
                  </li>
                ))}
                {snap.upcomingCommitments.slice(0, 4).map((t) => (
                  <li key={`due-${t.id}`}>
                    <button type="button" className="pv2-task-row-btn" onClick={() => openTask(t.id)}>
                      <span className="pv2-code">{t.code}</span>
                      <span>{t.title}</span>
                    </button>
                    <span className={`pv2-num ${t.isOverdue ? 'pv2-attn-text' : 'pv2-subtext'}`}>
                      {t.dueAt ? formatDateForCalendar(t.dueAt.slice(0, 10), cal, i18n.language, 'short') : '—'}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          </div>

          <aside className="pv2-overview-side">
            <section className="pv2-section">
              <h2 className="pv2-section-title">{isFa ? 'وضعیت‌های مستقل پروژه' : 'Five independent states'}</h2>
              <dl className="pv2-state-dl">
                <div>
                  <dt>{isFa ? 'اجرا' : 'Execution'}</dt>
                  <dd>{getLabel(EXECUTION_STATUS_LABELS, fiveStates.execution, i18n.language)}</dd>
                </div>
                <div>
                  <dt>{isFa ? 'زمان‌بندی' : 'Schedule'}</dt>
                  <dd className={`pv2-state-${fiveStates.schedule}`}>{getLabel(SCHEDULE_STATUS_LABELS, fiveStates.schedule, i18n.language)}</dd>
                </div>
                <div>
                  <dt>{isFa ? 'مسدودیت' : 'Blocking'}</dt>
                  <dd className={fiveStates.blocking.openCount > 0 ? 'pv2-attn-text' : undefined}>
                    {fiveStates.blocking.openCount > 0
                      ? isFa ? `${formatCount(fiveStates.blocking.openCount, i18n.language)} باز` : `${fiveStates.blocking.openCount} open`
                      : isFa ? 'بدون مانع' : 'Clear'}
                  </dd>
                </div>
                <div>
                  <dt>{isFa ? 'بازبینی و پذیرش' : 'Review'}</dt>
                  <dd>{getLabel(ACCEPTANCE_STATUS_LABELS, fiveStates.review.acceptanceStatus, i18n.language)}</dd>
                </div>
                <div>
                  <dt>{isFa ? 'خروجی‌های موجود' : 'Available output'}</dt>
                  <dd>
                    {isFa
                      ? `${formatCount(fiveStates.availableOutput.assetCount, i18n.language)} دارایی · ${formatCount(fiveStates.availableOutput.productCount, i18n.language)} محصول`
                      : `${fiveStates.availableOutput.assetCount} assets · ${fiveStates.availableOutput.productCount} products`}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="pv2-section">
              <h2 className="pv2-section-title">{isFa ? 'ابزارهای داده‌ای پروژه' : 'Project data tools'}</h2>
              <nav className="pv2-tool-links" aria-label={isFa ? 'ابزارهای پروژه' : 'Project tools'}>
                <Link to={`${baseProjectPath}/catalog`}><Database size={14} /><span>{isFa ? 'کاتالوگ داده' : 'Catalog'}</span></Link>
                <Link to={`${baseProjectPath}/acquisitions`}><Workflow size={14} /><span>{isFa ? 'گردآوری منابع' : 'Acquisitions'}</span></Link>
                <Link to={`${baseProjectPath}/quality`}><ShieldCheck size={14} /><span>{isFa ? 'کنترل کیفیت' : 'Quality'}</span></Link>
                <Link to={`${baseProjectPath}/operations`}><ListChecks size={14} /><span>{isFa ? 'عملیات و خط‌ها' : 'Operations'}</span></Link>
                <Link to={`${baseProjectPath}/products`}><Package size={14} /><span>{isFa ? 'محصولات داده' : 'Products'}</span></Link>
                <Link to={`${baseProjectPath}/storage`}><HardDrive size={14} /><span>{isFa ? 'ذخیره‌سازی' : 'Storage'}</span></Link>
              </nav>
            </section>

            <section className="pv2-section">
              <h2 className="pv2-section-title">{isFa ? 'مسئولیت تیم‌ها' : 'Team responsibilities'}</h2>
              <ul className="pv2-clean-list">
                {snap.teamResponsibilities.map((tm) => (
                  <li key={tm.teamId}>
                    <span>{tm.teamName}</span>
                    <span className="pv2-subtext">
                      {isFa
                        ? `${formatCount(tm.activeTaskCount, i18n.language)} باز${tm.blockedCount > 0 ? ` · ${formatCount(tm.blockedCount, i18n.language)} مسدود` : ''}`
                        : `${tm.activeTaskCount} active`}
                    </span>
                  </li>
                ))}
              </ul>
            </section>

            <section className="pv2-section">
              <h2 className="pv2-section-title">{isFa ? 'آخرین تغییرات' : 'Recent activity'}</h2>
              <ul className="pv2-clean-list">
                {snap.recentActivity.slice(0, 5).map((ev) => (
                  <li key={ev.id} className="pv2-activity-mini">
                    <strong>{ev.actorName}:</strong> {ev.summary}
                  </li>
                ))}
              </ul>
            </section>
          </aside>
        </div>
        </>
      )}

      {activeTab === 'activities' && (
        <div>
          <SectionTabs
            items={[
              { id: 'list', label: isFa ? 'فهرست' : 'List' },
              { id: 'board', label: isFa ? 'تخته' : 'Board' },
              { id: 'wbs', label: isFa ? 'ساختار کار' : 'WBS' },
            ]}
            activeId={activitiesSub}
            onChange={(id) => setTab('activities', id)}
            ariaLabel={isFa ? 'نمای فعالیت‌ها' : 'Activity views'}
          />
          {activitiesSub === 'list' && (
            <ProjectListView
              projectId={project.id}
              tasks={tasks}
              wbs={wbsQuery.data ?? null}
              users={eligibleOptions.users}
              teams={eligibleOptions.teams}
              canEdit={project.canEdit}
              onSelectTask={(id) => openTask(id)}
              onToast={(msg) => setToast(msg)}
            />
          )}
          {activitiesSub === 'board' && (
            <ProjectKanbanView
              projectId={project.id}
              tasks={tasks}
              canEdit={project.canEdit}
              onSelectTask={(id) => openTask(id)}
              onToast={(msg) => setToast(msg)}
            />
          )}
          {activitiesSub === 'wbs' && wbsQuery.data && (
            <ProjectWbsView
              projectId={project.id}
              wbs={wbsQuery.data}
              canEdit={project.canEdit}
              onSelectTask={(id) => openTask(id)}
              onToast={(msg) => setToast(msg)}
            />
          )}
        </div>
      )}

      {activeTab === 'planning' && (
        <div>
          <SectionTabs
            items={[
              { id: 'timeline', label: isFa ? 'خط زمانی' : 'Timeline' },
              { id: 'calendar', label: isFa ? 'تقویم' : 'Calendar' },
              { id: 'dependencies', label: isFa ? 'وابستگی‌ها' : 'Dependencies' },
              { id: 'resources', label: isFa ? 'ظرفیت' : 'Resources' },
            ]}
            activeId={planningSub}
            onChange={(id) => setTab('planning', id)}
            ariaLabel={isFa ? 'نمای برنامه‌ریزی' : 'Planning views'}
          />
          {planningQuery.isLoading || !planningBundle ? (
            <LoadingPlates count={3} />
          ) : (
            <Suspense fallback={<LoadingPlates count={3} />}>
              {planningSub === 'timeline' && (
                <LazyProjectTimelineView
                  bundle={planningBundle}
                  onOpenTask={(id) => openTask(id)}
                  onToast={(msg) => setToast(msg)}
                />
              )}
              {planningSub === 'calendar' && (
                <LazyProjectCalendarView
                  bundle={planningBundle}
                  onOpenTask={(id) => openTask(id)}
                  onToast={(msg) => setToast(msg)}
                />
              )}
              {planningSub === 'dependencies' && (
                <LazyProjectDependenciesView
                  bundle={planningBundle}
                  onOpenTask={(id) => openTask(id)}
                  onToast={(msg) => setToast(msg)}
                />
              )}
              {planningSub === 'resources' && (
                <LazyProjectResourcesView
                  bundle={planningBundle}
                  windowDays={resourceWindowDays}
                  onChangeWindowDays={setResourceWindowDays}
                  onToast={(msg) => setToast(msg)}
                />
              )}
            </Suspense>
          )}
        </div>
      )}

      {activeTab === 'data' && (
        planningQuery.isLoading || !planningBundle ? (
          <LoadingPlates count={3} />
        ) : (
          <Suspense fallback={<LoadingPlates count={3} />}>
            <LazyProjectDataLinksView bundle={planningBundle} onToast={(msg) => setToast(msg)} />
          </Suspense>
        )
      )}

      {activeTab === 'deliverables' && (
        planningQuery.isLoading || !planningBundle ? (
          <LoadingPlates count={3} />
        ) : (
          <Suspense fallback={<LoadingPlates count={3} />}>
            <LazyProjectDeliverablesView bundle={planningBundle} onToast={(msg) => setToast(msg)} />
          </Suspense>
        )
      )}

      {activeTab === 'members' && (
        <ProjectMembersView
          projectId={project.id}
          members={membersQuery.data?.items ?? []}
          allUsers={eligibleOptions.users}
          canEdit={project.canEdit}
          onToast={(msg) => setToast(msg)}
        />
      )}

      {activeTab === 'more' && (
        <div>
          <SectionTabs
            items={[
              { id: 'exceptions', label: isFa ? 'ریسک‌ها و مسائل' : 'Risks & Issues' },
              { id: 'changes', label: isFa ? 'کنترل و تغییرات' : 'Control & Changes' },
              { id: 'history', label: isFa ? 'تاریخچه' : 'History' },
              { id: 'lifecycle', label: isFa ? 'چرخه عمر و بایگانی' : 'Lifecycle' },
              { id: 'settings', label: isFa ? 'تنظیمات' : 'Settings' },
            ]}
            activeId={moreSub}
            onChange={(id) => setTab('more', id)}
            ariaLabel={isFa ? 'بخش‌های تکمیلی پروژه' : 'More project sections'}
          />
          {moreSub === 'exceptions' && (
            planningQuery.isLoading || !planningBundle ? (
              <LoadingPlates count={3} />
            ) : (
              <Suspense fallback={<LoadingPlates count={3} />}>
                <LazyProjectExceptionsView bundle={planningBundle} onToast={(msg) => setToast(msg)} />
              </Suspense>
            )
          )}
          {moreSub === 'changes' && (
            planningQuery.isLoading || !planningBundle ? (
              <LoadingPlates count={3} />
            ) : (
              <Suspense fallback={<LoadingPlates count={3} />}>
                <LazyProjectControlView bundle={planningBundle} mode="changes" onToast={(msg) => setToast(msg)} />
              </Suspense>
            )
          )}
          {moreSub === 'history' && (
            planningBundle ? (
              <Suspense fallback={<LoadingPlates count={3} />}>
                <LazyProjectControlView bundle={planningBundle} mode="history" onToast={(msg) => setToast(msg)} />
              </Suspense>
            ) : (
              <ProjectHistoryView items={historyQuery.data?.items ?? []} />
            )
          )}
          {moreSub === 'lifecycle' && (
            planningQuery.isLoading || !planningBundle ? (
              <LoadingPlates count={3} />
            ) : (
              <Suspense fallback={<LoadingPlates count={3} />}>
                <LazyProjectControlView bundle={planningBundle} mode="lifecycle" onToast={(msg) => setToast(msg)} />
              </Suspense>
            )
          )}
          {moreSub === 'settings' && (
            <section className="pv2-section pv2-settings-box">
              <h2 className="pv2-section-title">{isFa ? 'تنظیمات و قواعد پروژه' : 'Project settings & policies'}</h2>
              <dl className="pv2-state-dl">
                <div><dt>{isFa ? 'کد کوتاه' : 'Code'}</dt><dd className="pv2-code">{project.code}</dd></div>
                <div><dt>{isFa ? 'فضای کاری' : 'Workspace'}</dt><dd>{project.workspaceName}</dd></div>
                <div><dt>{isFa ? 'بازبینی الزامی پیش از تکمیل' : 'Mandatory review'}</dt><dd>{snap.requiresReviewerForCompletion ? (isFa ? 'بله' : 'Yes') : (isFa ? 'خیر' : 'No')}</dd></div>
                <div><dt>{isFa ? 'وضعیت آرشیو' : 'Status'}</dt><dd>{project.status === 'active' ? (isFa ? 'فعال' : 'Active') : (isFa ? 'آرشیو شده' : 'Archived')}</dd></div>
                <div><dt>{isFa ? 'حوزه‌های داده' : 'Data domains'}</dt><dd>{project.dataDomains.join('، ') || '—'}</dd></div>
              </dl>
              {project.canEdit && (
                <Button type="button" variant="secondary" onClick={() => setShowEditDialog(true)}>
                  {isFa ? 'ویرایش تنظیمات پروژه' : 'Edit project settings'}
                </Button>
              )}
            </section>
          )}
        </div>
      )}

      {inspectedTask && (
        <WorkItemInspector
          item={toUnifiedWorkItem(inspectedTask, project.workspaceName)}
          userId={user?.id ?? ''}
          assignees={eligibleOptions.users}
          onClose={() => openTask(null)}
          onToast={(msg) => setToast(msg)}
          projectContext={{
            task: inspectedTask,
            subtasks: tasks.filter((t) => t.parentTaskId === inspectedTask.id),
            eligibleOptions,
            onPrev: inspectedIndex > 0 ? () => openTask(tasks[inspectedIndex - 1].id) : undefined,
            onNext: inspectedIndex >= 0 && inspectedIndex < tasks.length - 1 ? () => openTask(tasks[inspectedIndex + 1].id) : undefined,
            onSelectSubtask: (id) => openTask(id),
            statusLabel: getLabel(TASK_STATUS_LABELS, inspectedTask.status, i18n.language),
          }}
        />
      )}

      <ProjectCreateEditDialog
        open={showEditDialog}
        mode="edit"
        initialProject={project}
        options={eligibleOptions}
        onClose={() => setShowEditDialog(false)}
        onSaved={() => setToast(isFa ? 'تغییرات پروژه ذخیره شد.' : 'Project updated.')}
      />

      {toast && <Toast message={toast} onDismiss={() => setToast(null)} />}
    </PageContainer>
  )
}
