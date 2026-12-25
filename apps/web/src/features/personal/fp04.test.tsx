import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

vi.hoisted(() => {
  ;(globalThis as unknown as { __DATARIS_PREVIEW_MODE__?: boolean }).__DATARIS_PREVIEW_MODE__ = true
})

import i18n from '../../shared/i18n'
import * as runtime from '../../shared/runtime'
import { IdentityContext, type IdentityContextValue } from '../identity/identity-context'
import { PersonalDailyPage } from './PersonalDailyPage'
import { InboxPage } from './InboxPage'
import { CalendarPage } from './CalendarPage'
import { CollaborationThread } from './CollaborationThread'
import { BookmarksPage } from './BookmarksPage'
import { togglePinnedItem, recordRecentItem } from '../../shared/navigation/quickAccess'

function makeIdentity(overrides?: Record<string, unknown>): IdentityContextValue {
  const user = {
    id: 'usr-12',
    display_name: 'مازیار خسروی',
    email: 'm.khosravi@dataris.local',
    email_verified: true,
    audience: 'internal',
    experience_profile: 'E04',
    ...overrides,
  }
  return {
    user: user as unknown as IdentityContextValue['user'],
    loading: false,
    error: false,
    signOut: vi.fn().mockResolvedValue(undefined),
  }
}

function renderWithProviders(
  ui: React.ReactElement,
  route = '/my-work',
  identityOverrides?: Record<string, unknown>,
) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <IdentityContext.Provider value={makeIdentity(identityOverrides)}>
        <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
      </IdentityContext.Provider>
    </QueryClientProvider>,
  )
}

function mockFetch(routes: Record<string, unknown>) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    for (const [needle, payload] of Object.entries(routes)) {
      if (url.includes(needle)) {
        return new Response(JSON.stringify(payload), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
    }
    return new Response(JSON.stringify({}), {
      status: 200,
      headers: { 'Content-Type': 'application/json' },
    })
  })
}

beforeEach(async () => {
  await i18n.changeLanguage('fa')
  localStorage.clear()
  vi.spyOn(runtime, 'isPreviewMode').mockReturnValue(true)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
})

describe('FP-04 PersonalDailyPage', () => {
  it('renders role-tailored headings for E04 and E01', async () => {
    mockFetch({
      '/daily': {
        profile: 'E04',
        todayYmd: '2026-12-20',
        timezone: 'Asia/Tehran',
        counts: { today: 2, overdue: 1, blocked: 1, awaitingReview: 1, inProgress: 2, pendingDecisions: 1, unreadInbox: 3, actionInbox: 2 },
        focusItems: [{ id: 'f1', title: 'بررسی خطای خزش', subtitle: 'منبع انرژی', meta: 'فوری', tone: 'danger', to: '/sources' }],
        immediateWork: [],
        pendingDecisions: [],
        upcomingCommitments: [],
        recentActivity: [],
      },
      '/work': {
        items: [],
        total: 0,
        today: '2026-12-20',
        timezone: 'Asia/Tehran',
        projects: [],
        workspaces: [],
        assignees: [],
        can_manage_team: false,
      },
    })

    renderWithProviders(<PersonalDailyPage />, '/my-work', { experience_profile: 'E04' })
    expect(await screen.findByRole('heading', { name: /میز کار مهندسی/ })).toBeInTheDocument()
    expect(await screen.findByText('بررسی خطای خزش')).toBeInTheDocument()

    cleanup()
    renderWithProviders(<PersonalDailyPage />, '/my-work', { experience_profile: 'E01' })
    expect(await screen.findByRole('heading', { name: /خلاصه مدیریتی امروز/ })).toBeInTheDocument()
  })

  it('shows honest UnavailableState in Connected Mode', async () => {
    vi.spyOn(runtime, 'isPreviewMode').mockReturnValue(false)
    renderWithProviders(<PersonalDailyPage />)
    expect(await screen.findByText(/فضای شخصی نیازمند داده شبیه‌سازی است/)).toBeInTheDocument()
  })

  it('denies external E07 user access to internal personal workspace', async () => {
    renderWithProviders(<PersonalDailyPage />, '/my-work', {
      audience: 'external',
      experience_profile: 'E07',
    })
    expect(await screen.findByText(/دسترسی به محیط داخلی محدود است/)).toBeInTheDocument()
  })
})

describe('FP-04 InboxPage, CalendarPage, CollaborationThread & BookmarksPage', () => {
  it('renders master-detail InboxPage with explicit personal-state independence notice', async () => {
    mockFetch({
      '/inbox': {
        items: [
          {
            id: 'inb-1',
            kind: 'review_requested',
            title: 'بازبینی کیفیت مجموعه نیروگاه‌ها',
            summary: 'نیازمند تأیید شواهد',
            entityKind: 'task',
            entityId: 'tsk-1',
            senderId: 'usr-12',
            senderName: 'مازیار خسروی',
            recipientUserIds: ['usr-22'],
            projectId: 'proj-1',
            projectName: 'پایش نیروگاه‌ها',
            workspaceId: 'ws-1',
            actionRequired: true,
            status: 'open',
            createdAt: '2026-12-20T08:00:00Z',
            dueAt: '2026-12-21',
            decisionId: null,
            isRead: true,
            isArchived: false,
            isResolved: false,
            isSentByMe: false,
            snoozedUntil: null,
            decision: null,
            targetRoute: '/my-work',
          },
        ],
        decisions: [],
        unread_count: 0,
        action_count: 1,
        pending_decisions_count: 0,
        is_external: false,
        today: '2026-12-20',
      },
      '/collaboration': { items: [], mentionable: [], is_external: false, can_post: true },
    })

    renderWithProviders(<InboxPage />, '/inbox')
    expect((await screen.findAllByText('بازبینی کیفیت مجموعه نیروگاه‌ها')).length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText(/هرگز کار یا تأیید اصلی را تکمیل نمی‌کنند/)).toBeInTheDocument()
  })

  it('switches CalendarPage between Jalali and Gregorian views', async () => {
    mockFetch({
      '/calendar': {
        events: [
          {
            id: 'ev-1',
            kind: 'milestone',
            title: 'تحویل فاز نخست',
            date: '2026-12-20',
            endDate: '2026-12-20',
            timestamp: null,
            isDateOnly: true,
            isNonWorking: false,
            entityKind: 'project',
            entityId: 'proj-1',
            projectId: 'proj-1',
            projectName: 'پایش انرژی',
            workspaceId: 'ws-1',
            status: 'open',
            priority: 'high',
            canReschedule: false,
            targetRoute: '/workspaces/ws-1/projects/proj-1',
          },
        ],
        today: '2026-12-20',
        simulation_now: '2026-12-20T09:00:00Z',
        timezone: 'Asia/Tehran',
        working_days: ['sat', 'sun', 'mon', 'tue', 'wed'],
        week_starts_on: 'sat',
        projects: [{ id: 'proj-1', name: 'پایش انرژی' }],
      },
    })

    renderWithProviders(<CalendarPage />, '/calendar')
    expect((await screen.findAllByText(/آذر ۱۴۰۵/)).length).toBeGreaterThanOrEqual(1)

    fireEvent.click(screen.getByRole('button', { name: 'میلادی' }))
    await waitFor(() => {
      expect(screen.getAllByText(/دسامبر ۲۰۲۶/).length).toBeGreaterThanOrEqual(1)
    })
  })

  it('defaults CollaborationThread to safe internal visibility', async () => {
    mockFetch({
      '/collaboration': {
        items: [],
        mentionable: [{ id: 'usr-22', displayName: 'مهدی توکلی', title: 'سرپرست کیفیت' }],
        is_external: false,
        can_post: true,
      },
    })

    renderWithProviders(<CollaborationThread entityKind="task" entityId="tsk-1" />)
    expect(await screen.findByPlaceholderText(/یادداشت داخلی/)).toBeInTheDocument()
  })

  it('renders BookmarksPage grouped by entity kind and removes items cleanly', async () => {
    togglePinnedItem('usr-12', {
      id: 'tsk-9',
      kind: 'work_item',
      title: 'بازبینی اسکیمای نیروگاه',
      to: '/my-work?inspect=tsk-9',
    })
    recordRecentItem('usr-12', {
      id: 'proj-1',
      kind: 'project',
      title: 'پایش مراکز صنعتی',
      to: '/workspaces/ws-1/projects/proj-1',
    })

    renderWithProviders(<BookmarksPage />, '/bookmarks')
    expect(await screen.findByText('بازبینی اسکیمای نیروگاه')).toBeInTheDocument()
    expect(screen.getByText('پایش مراکز صنعتی')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'حذف نشان' }))
    await waitFor(() => {
      expect(screen.queryByText('بازبینی اسکیمای نیروگاه')).not.toBeInTheDocument()
    })
  })
})
