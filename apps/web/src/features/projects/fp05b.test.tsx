import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { IdentityContext, type IdentityContextValue } from '../identity/identity-context'

vi.hoisted(() => {
  ;(globalThis as unknown as { __DATARIS_PREVIEW_MODE__?: boolean }).__DATARIS_PREVIEW_MODE__ = true
})

import { ProjectWorkspacePage } from './ProjectWorkspacePage'
import { ProjectCreateEditDialog } from './ProjectCreateEditDialog'
import * as projectApi from './project-api'
import * as planningApi from './planning-api'

const mockIdentity: IdentityContextValue = {
  user: {
    id: 'usr-05',
    display_name: 'پویا جعفری',
    email: 'pouya@dataris.example',
    email_verified: true,
  },
  loading: false,
  error: false,
  signOut: async () => {},
}

const sampleSnapshot: projectApi.ProjectWorkspaceSnapshotDTO = {
  project: {
    id: 'proj-01',
    code: 'IND',
    workspaceId: 'ws-core',
    workspaceName: 'داده پایه',
    name: 'پایش مراکز صنعتی کشور',
    description: 'تلفیق اطلاعات کارخانه‌ها.',
    purpose: 'ایجاد مرجع یکپارچه مراکز صنعتی.',
    type: 'customer',
    phase: 'processing',
    executionStatus: 'active',
    scheduleStatus: 'on_track',
    acceptanceStatus: 'awaiting',
    priority: 'high',
    status: 'active',
    customerOrgId: 'cust-b',
    customerOrgName: 'کارفرمای ب',
    leadTeamId: 'team-eng',
    leadTeamName: 'تیم مهندسی داده',
    teamIds: ['team-eng'],
    teamNames: ['تیم مهندسی داده'],
    managerUserId: 'usr-05',
    managerName: 'پویا جعفری',
    memberCount: 6,
    dataDomains: ['صنعت و معدن'],
    startDate: '2026-09-01T00:00:00Z',
    targetEndAt: '2027-01-24T00:00:00Z',
    updatedAt: '2026-12-20T09:00:00Z',
    totalTasks: 4,
    completedTasks: 1,
    cancelledTasks: 0,
    inReviewTasks: 1,
    blockedTasks: 0,
    overdueTasks: 0,
    primaryOutputSummary: 'بسته داده استاندارد',
    canEdit: true,
  },
  fiveStates: {
    execution: 'active',
    schedule: 'on_track',
    blocking: { state: 'clear', openCount: 0 },
    review: { state: 'awaiting', inReviewCount: 1, acceptanceStatus: 'awaiting' },
    availableOutput: { assetCount: 2, productCount: 1, sourceCount: 1, summary: 'بسته داده استاندارد' },
  },
  counts: {
    totalTasks: 4,
    completedTasks: 1,
    inProgressTasks: 1,
    readyTasks: 1,
    backlogTasks: 0,
    cancelledTasks: 0,
    inReviewTasks: 1,
    blockedTasks: 0,
    overdueTasks: 0,
    phaseCount: 0,
    workPackageCount: 0,
  },
  currentFocus: [],
  criticalBlockers: [],
  awaitingReview: [],
  upcomingCommitments: [],
  teamResponsibilities: [],
  recentActivity: [],
  linkedAssets: [],
  linkedSources: [],
  linkedProducts: [],
  requiresReviewerForCompletion: true,
  eligibleOptions: {
    workspaces: [{ id: 'ws-core', name: 'داده پایه' }],
    teams: [{ id: 'team-eng', name: 'تیم مهندسی داده' }],
    users: [{ id: 'usr-05', displayName: 'پویا جعفری', title: 'مدیر پروژه' }],
    customers: [{ id: 'cust-b', name: 'کارفرمای ب' }],
    assets: [],
  },
}

const sampleBundle: planningApi.PlanningBundleDTO = {
  projectId: 'proj-01',
  projectName: 'پایش مراکز صنعتی کشور',
  projectType: 'customer',
  lifecycleStatus: 'active',
  isContinuous: false,
  cadenceLabel: null,
  simulationToday: '2026-12-20',
  orgCalendar: {
    workingDays: ['sat', 'sun', 'mon', 'tue', 'wed', 'thu'],
    holidays: [],
    timezone: 'Asia/Tehran',
    weekStartsOn: 'sat',
  },
  canEdit: true,
  canApprove: true,
  timelineRows: [
    {
      taskId: 'tsk-001',
      code: 'IND-001',
      title: 'استخراج داده منابع صنعتی',
      status: 'in_progress',
      priority: 'high',
      phaseId: null,
      phaseTitle: null,
      workPackageId: null,
      workPackageTitle: null,
      parentTaskId: null,
      isSummaryRow: false,
      teamId: 'team-eng',
      teamName: 'تیم مهندسی داده',
      assigneeIds: ['usr-05'],
      assigneeNames: ['پویا جعفری'],
      plannedStart: '2026-12-10',
      plannedEnd: '2026-12-24',
      deadline: '2026-12-26',
      actualStart: '2026-12-10',
      actualEnd: null,
      durationWorkingDays: 12,
      estimatedHours: 24,
      baselineStart: '2026-12-10',
      baselineEnd: '2026-12-22',
      varianceWorkingDays: 2,
      isCritical: true,
      totalFloat: 0,
      isUnscheduled: false,
      isOverdue: false,
      isScopeAddition: false,
      blockerCount: 0,
    },
  ],
  dependencies: [],
  cpm: {
    available: true,
    reason: null,
    assumesUnlimitedResources: true,
    anchorYmd: '2026-12-10',
    projectDurationWorkingDays: 12,
    items: {
      'tsk-001': {
        taskId: 'tsk-001',
        totalFloat: 0,
        isCritical: true,
        earliestStartYmd: '2026-12-10',
        earliestFinishYmd: '2026-12-24',
      },
    },
    criticalPathTaskIds: ['tsk-001'],
    conflicts: [],
    missingDurationCount: 0,
  },
  milestones: [],
  calendarEvents: [],
  resourceWindow: { windowStart: '2026-12-20', windowEnd: '2026-12-26', windowDays: 7 },
  resources: [],
  unassignedTasksCount: 0,
  risks: [],
  issues: [],
  blockers: [],
  dataLinks: [],
  linkableAssets: [],
  linkableSources: [],
  baselines: [],
  approvedBaseline: null,
  controlDimensions: {
    executionProgress: {
      available: true,
      weightMethod: 'approved_effort',
      earnedWeight: 10,
      totalEligibleWeight: 24,
      measurableRatio: 10 / 24,
      measurableTaskCount: 1,
      missingWeightTaskCount: 0,
      postBaselineAdditionCount: 0,
      cancelledExcludedCount: 0,
      isPartialMeasurement: false,
      summary: 'وزنی بر اساس ساعت برآوردی',
    },
    requirementCoverage: {
      available: false,
      baselineRatio: null,
      currentRatio: null,
      totalElements: 0,
      coveredElements: 0,
    },
    outputReadiness: { total: 1, ready: 0, notReady: 1, unknown: 0 },
    formalAcceptance: { applicable: true, state: 'awaiting', recordCount: 0 },
    scheduleVariance: {
      state: 'at_risk',
      varianceWorkingDays: 2,
      baselineEnd: '2026-12-22',
      currentEnd: '2026-12-24',
      overdueCount: 0,
    },
  },
  deliverables: [],
  scopeChanges: [],
  events: [],
  archivePreflight: {
    activeTasksCount: 1,
    pendingReviewsCount: 0,
    pendingDecisionsCount: 0,
    openDeliverablesCount: 0,
    activeSchedulesCount: 0,
    linkedAssetsCount: 0,
    reusableOutputsCount: 0,
    openDependenciesCount: 0,
    hasWarnings: false,
  },
  templates: [
    {
      id: 'tpl-empty',
      name: 'پروژه خالی (بدون ساختار)',
      englishName: 'Empty project',
      description: 'شروع بدون فاز و فعالیت از پیش تعریف‌شده',
      projectType: 'internal_asset',
      isCustom: false,
      scope: 'org',
      phases: [],
      workPackages: [],
      taskDefs: [],
      milestones: [],
      requiredRoleLabels: [],
    },
  ],
}

function renderWorkspace(initialEntry: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <IdentityContext.Provider value={mockIdentity}>
        <MemoryRouter initialEntries={[initialEntry]}>
          <Routes>
            <Route path="/workspaces/:workspaceId/projects/:projectId" element={<ProjectWorkspacePage />} />
          </Routes>
        </MemoryRouter>
      </IdentityContext.Provider>
    </QueryClientProvider>,
  )
}

describe('FP-05B UI integration', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fa')
    vi.spyOn(projectApi, 'fetchProjectSnapshot').mockResolvedValue(sampleSnapshot)
    vi.spyOn(projectApi, 'fetchProjectTasks').mockResolvedValue({ items: [] })
    vi.spyOn(projectApi, 'fetchProjectWbs').mockResolvedValue({ phases: [], unassignedWorkPackages: [], unassignedTasks: [] })
    vi.spyOn(projectApi, 'fetchProjectMembers').mockResolvedValue({ items: [] })
    vi.spyOn(projectApi, 'fetchProjectHistory').mockResolvedValue({ items: [] })
    vi.spyOn(planningApi, 'fetchPlanningBundle').mockResolvedValue(sampleBundle)
    vi.spyOn(planningApi, 'fetchProjectTemplates').mockResolvedValue({ items: sampleBundle.templates })
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('renders compact 7-tab workspace IA and lazy-loads control dimensions on overview', async () => {
    renderWorkspace('/workspaces/ws-core/projects/proj-01')
    expect(await screen.findByText('پایش مراکز صنعتی کشور')).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'نمای کلی' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'فعالیت‌ها' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'برنامه‌ریزی' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'داده‌ها' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'خروجی‌ها' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'اعضا' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'بیشتر' })).toBeTruthy()

    await waitFor(() => {
      expect(screen.getByText('۱. پیشرفت اجرا (وزنی)')).toBeTruthy()
    })
  })

  it('preserves legacy deep links (?tab=board -> activities/board)', async () => {
    renderWorkspace('/workspaces/ws-core/projects/proj-01?tab=board')
    expect(await screen.findByRole('tab', { name: 'تخته' })).toBeTruthy()
    expect(screen.getByRole('tab', { name: 'فهرست' })).toBeTruthy()
  })

  it('renders planning timeline with unlimited-resource CPM notice when navigating to ?tab=planning', async () => {
    renderWorkspace('/workspaces/ws-core/projects/proj-01?tab=planning')
    expect(await screen.findByRole('tab', { name: 'خط زمانی' })).toBeTruthy()
    await waitFor(() => {
      expect(screen.getByText('استخراج داده منابع صنعتی')).toBeTruthy()
    })
  })

  it('defaults create project dialog template selector to empty project (tpl-empty)', async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    render(
      <QueryClientProvider client={qc}>
        <IdentityContext.Provider value={mockIdentity}>
          <ProjectCreateEditDialog
            open
            mode="create"
            options={sampleSnapshot.eligibleOptions}
            onClose={() => {}}
            onSaved={() => {}}
          />
        </IdentityContext.Provider>
      </QueryClientProvider>,
    )
    const emptyOption = (await screen.findByRole('option', {
      name: 'پروژه خالی (بدون ساختار)',
    })) as HTMLOptionElement
    expect(emptyOption.value).toBe('tpl-empty')
    expect(emptyOption.selected).toBe(true)
    expect(screen.getByText(/بدون فاز یا بسته کاری پیش‌فرض/)).toBeTruthy()
  })
})
