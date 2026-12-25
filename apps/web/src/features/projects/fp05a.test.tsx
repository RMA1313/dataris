import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import i18n from '../../shared/i18n'
import { IdentityContext, type IdentityContextValue } from '../identity/identity-context'

vi.hoisted(() => {
  ;(globalThis as unknown as { __DATARIS_PREVIEW_MODE__?: boolean }).__DATARIS_PREVIEW_MODE__ = true
})

import { ProjectPortfolioPage } from './ProjectPortfolioPage'
import { ProjectWorkspacePage } from './ProjectWorkspacePage'
import * as projectApi from './project-api'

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

const sampleProject: projectApi.ProjectPortfolioItemDTO = {
  id: 'proj-01',
  code: 'IND',
  workspaceId: 'ws-core',
  workspaceName: 'داده پایه',
  name: 'پایش مراکز صنعتی کشور',
  description: 'تلفیق اطلاعات کارخانه‌ها و شهرک‌های صنعتی.',
  purpose: 'ایجاد مرجع یکپارچه مراکز صنعتی کشور.',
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
  totalTasks: 20,
  completedTasks: 8,
  cancelledTasks: 1,
  inReviewTasks: 1,
  blockedTasks: 1,
  overdueTasks: 0,
  primaryOutputSummary: 'بسته داده استاندارد کارخانه‌ها',
  canEdit: true,
}

const sampleTask: projectApi.ProjectTaskDTO = {
  id: 'tsk-010',
  code: 'IND-010',
  projectId: 'proj-01',
  projectName: 'پایش مراکز صنعتی کشور',
  workspaceId: 'ws-core',
  title: 'اصلاح مغایرت کد پستی شهرک‌های صنعتی',
  description: 'بررسی نمونه شمالی و تطبیق با مرجع.',
  status: 'in_progress',
  priority: 'high',
  taskType: 'remediation',
  phaseId: 'ph-1',
  phaseTitle: '۲. پردازش و کنترل کیفیت',
  workPackageId: 'wp-1',
  workPackageTitle: 'ارزیابی و تضمین کیفیت',
  parentTaskId: null,
  sortOrder: 10,
  assigneeIds: ['usr-12'],
  assigneeNames: ['مازیار خسروی'],
  collaboratorIds: [],
  reviewerUserId: 'usr-22',
  reviewerName: 'مهدی توکلی',
  teamId: 'team-eng',
  teamName: 'تیم مهندسی داده',
  plannedStartAt: null,
  dueAt: '2026-12-28T00:00:00Z',
  estimatedHours: 8,
  blockerState: 'none',
  blockerNote: null,
  blockerResponseNote: null,
  previousStatusBeforeBlock: null,
  requiresEvidence: false,
  evidenceNote: null,
  criteria: [],
  cancellationReason: null,
  isExecutionDriven: false,
  linkedQualityIssueId: null,
  linkedQualityIssueOpen: false,
  subtaskCount: 0,
  completedSubtaskCount: 0,
  incompleteMandatorySubtaskCount: 0,
  entityRefs: [],
  isOverdue: false,
  dependsOnTaskIds: [],
  updatedAt: '2026-12-20T09:00:00Z',
  createdAt: '2026-12-01T09:00:00Z',
  completedAt: null,
  canEdit: true,
}

function renderWithProviders(ui: React.ReactNode, initialEntry = '/projects') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <IdentityContext.Provider value={mockIdentity}>
        <MemoryRouter initialEntries={[initialEntry]}>
          {ui}
        </MemoryRouter>
      </IdentityContext.Provider>
    </QueryClientProvider>,
  )
}

describe('FP-05A UI views & navigation microcopy', () => {
  afterEach(() => {
    cleanup()
  })

  beforeEach(() => {
    vi.restoreAllMocks()
    localStorage.setItem('dataris.previewMode', 'true')
    void i18n.changeLanguage('fa')
  })

  it('distinguishes navigation microcopy: myWork is کارهای من and inbox is کارتابل', () => {
    expect(i18n.t('navigation.myWork')).toBe('کارهای من')
    expect(i18n.t('navigation.inbox')).toBe('کارتابل')
  })

  it('renders ProjectPortfolioPage with 3 switchable views and Persian search', async () => {
    vi.spyOn(projectApi, 'fetchProjectPortfolio').mockResolvedValue({
      items: [sampleProject],
      options: { workspaces: [{ id: 'ws-core', name: 'داده پایه' }], users: [], teams: [], customers: [], assets: [] },
    })

    renderWithProviders(<ProjectPortfolioPage />, '/projects')

    expect(await screen.findByText('پایش مراکز صنعتی کشور')).toBeTruthy()
    expect(screen.getByText('IND')).toBeTruthy()

    // Switch to Gallery view
    fireEvent.click(screen.getByRole('tab', { name: 'گالری' }))
    expect(await screen.findByText('ایجاد مرجع یکپارچه مراکز صنعتی کشور.')).toBeTruthy()

    // Switch to Grouped view
    fireEvent.click(screen.getByRole('tab', { name: 'گروه‌بندی' }))
    expect(await screen.findByRole('heading', { name: 'داده پایه' })).toBeTruthy()
  })

  it('renders ProjectWorkspacePage editorial overview with 5 independent states and transparent counts', async () => {
    vi.spyOn(projectApi, 'fetchProjectSnapshot').mockResolvedValue({
      project: sampleProject,
      requiresReviewerForCompletion: true,
      fiveStates: {
        execution: 'active',
        schedule: 'on_track',
        blocking: { state: 'blocked', openCount: 1 },
        review: { state: 'awaiting', inReviewCount: 1, acceptanceStatus: 'awaiting' },
        availableOutput: { assetCount: 3, productCount: 1, sourceCount: 2, summary: 'بسته داده استاندارد کارخانه‌ها' },
      },
      counts: {
        totalTasks: 20,
        completedTasks: 8,
        inProgressTasks: 4,
        readyTasks: 3,
        backlogTasks: 2,
        inReviewTasks: 1,
        blockedTasks: 1,
        cancelledTasks: 1,
        overdueTasks: 0,
        phaseCount: 3,
        workPackageCount: 4,
      },
      criticalBlockers: [],
      awaitingReview: [],
      upcomingCommitments: [],
      currentFocus: [sampleTask],
      teamResponsibilities: [{ teamId: 'team-eng', teamName: 'تیم مهندسی داده', memberCount: 4, activeTaskCount: 5, blockedCount: 1 }],
      linkedAssets: [],
      linkedSources: [],
      linkedProducts: [],
      recentActivity: [],
      eligibleOptions: { workspaces: [], users: [{ id: 'usr-12', displayName: 'مازیار خسروی', title: 'مهندس داده' }], teams: [], customers: [], assets: [] },
    })
    vi.spyOn(projectApi, 'fetchProjectTasks').mockResolvedValue({ items: [sampleTask] })

    renderWithProviders(
      <Routes>
        <Route path="/workspaces/:workspaceId/projects/:projectId" element={<ProjectWorkspacePage />} />
      </Routes>,
      '/workspaces/ws-core/projects/proj-01',
    )

    expect(await screen.findByText('پایش مراکز صنعتی کشور')).toBeTruthy()
    expect(screen.getByText(/تکمیل شده‌اند/)).toBeTruthy()
    expect(screen.getByText('وضعیت‌های مستقل پروژه')).toBeTruthy()
    expect(screen.getByText('اصلاح مغایرت کد پستی شهرک‌های صنعتی')).toBeTruthy()
  })

  it('supports Kanban accessible move menu and rolls back optimistically on command error', async () => {
    vi.spyOn(projectApi, 'fetchProjectSnapshot').mockResolvedValue({
      project: sampleProject,
      requiresReviewerForCompletion: true,
      fiveStates: {
        execution: 'active',
        schedule: 'on_track',
        blocking: { state: 'clear', openCount: 0 },
        review: { state: 'none', inReviewCount: 0, acceptanceStatus: 'awaiting' },
        availableOutput: { assetCount: 1, productCount: 0, sourceCount: 1, summary: '' },
      },
      counts: {
        totalTasks: 1, completedTasks: 0, inProgressTasks: 1, readyTasks: 0, backlogTasks: 0,
        inReviewTasks: 0, blockedTasks: 0, cancelledTasks: 0, overdueTasks: 0, phaseCount: 1, workPackageCount: 1,
      },
      criticalBlockers: [], awaitingReview: [], upcomingCommitments: [], currentFocus: [],
      teamResponsibilities: [], linkedAssets: [], linkedSources: [], linkedProducts: [], recentActivity: [],
      eligibleOptions: { workspaces: [], users: [], teams: [], customers: [], assets: [] },
    })
    vi.spyOn(projectApi, 'fetchProjectTasks').mockResolvedValue({ items: [sampleTask] })
    const transSpy = vi.spyOn(projectApi, 'transitionProjectTask').mockRejectedValue(new Error('نیازمند بازبینی'))

    renderWithProviders(
      <Routes>
        <Route path="/workspaces/:workspaceId/projects/:projectId" element={<ProjectWorkspacePage />} />
      </Routes>,
      '/workspaces/ws-core/projects/proj-01?tab=board',
    )

    const moveSelect = await screen.findByLabelText('انتقال IND-010')
    fireEvent.change(moveSelect, { target: { value: 'completed' } })

    await waitFor(() => expect(transSpy).toHaveBeenCalledWith('tsk-010', { status: 'completed' }))
    expect(await screen.findByText('نیازمند بازبینی')).toBeTruthy()
  })
})
