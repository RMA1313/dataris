import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'

vi.hoisted(() => {
  ;(globalThis as unknown as { __DATARIS_PREVIEW_MODE__?: boolean }).__DATARIS_PREVIEW_MODE__ = true
})

import '../../shared/i18n'
import i18n from '../../shared/i18n'
import * as runtime from '../../shared/runtime'
import { IdentityContext, type IdentityContextValue } from '../identity/identity-context'
import { OrganizationOverviewPage } from './OrganizationOverviewPage'
import { PeopleDirectoryPage } from './PeopleDirectoryPage'
import { OrgStructurePage } from './OrgStructurePage'
import { CapacityPage } from './CapacityPage'
import { AccessManagementPage } from './AccessManagementPage'

const INTERNAL_IDENTITY: IdentityContextValue = {
  user: {
    id: 'usr-01',
    display_name: 'مدیر سامانه',
    email: 'admin@example.invalid',
    email_verified: false,
    experience_profile: 'E01',
    audience: 'internal',
  } as IdentityContextValue['user'],
  loading: false,
  error: false,
  signOut: async () => {},
}

const EXTERNAL_IDENTITY: IdentityContextValue = {
  user: {
    id: 'cust-01',
    display_name: 'نماینده کارفرما',
    email: 'customer@example.invalid',
    email_verified: false,
    experience_profile: 'E07',
    audience: 'external',
  } as IdentityContextValue['user'],
  loading: false,
  error: false,
  signOut: async () => {},
}

function renderWithShell(ui: React.ReactElement, route = '/organization', identity: IdentityContextValue = INTERNAL_IDENTITY) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={queryClient}>
      <IdentityContext.Provider value={identity}>
        <MemoryRouter initialEntries={[route]}>{ui}</MemoryRouter>
      </IdentityContext.Provider>
    </QueryClientProvider>,
  )
}

function mockResponse(data: unknown, status = 200) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: () => Promise.resolve(data),
  } as Response)
}

describe('FP-03 organization UI components', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('fa')
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('denies organization pages to external (E07) audience', async () => {
    renderWithShell(<OrganizationOverviewPage />, '/organization', EXTERNAL_IDENTITY)
    expect(await screen.findByRole('alert')).toHaveTextContent(i18n.t('org.states.restrictedTitle'))
  })

  it('shows honest UnavailableState when running in Connected Mode', async () => {
    vi.spyOn(runtime, 'isPreviewMode').mockReturnValue(false)
    renderWithShell(<OrganizationOverviewPage />, '/organization', INTERNAL_IDENTITY)
    expect(await screen.findByText(i18n.t('org.states.connectedTitle'))).toBeInTheDocument()
  })

  it('renders OrganizationOverviewPage metrics and live exceptions', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/_preview/org/overview')) {
        return mockResponse({
          organization: {
            id: 'org-1',
            name: 'پژوهشکده آزمایشی',
            english_name: 'Test Lab',
            created_at: '2026-01-01T00:00:00Z',
            summary: 'محیط نمونه',
            domain: 'داده پژوهشی',
            ownerUserId: 'usr-01',
            owner_name: 'مدیر سامانه',
            website: null,
            defaultLanguage: 'fa',
            timezone: 'Asia/Tehran',
            workingDays: ['sat', 'sun', 'mon', 'tue', 'wed'],
            dailyWorkingHours: 8,
            weekStartsOn: 'sat',
            holidays: [],
          },
          summary: {
            active_members: 29,
            total_members: 30,
            active_teams: 6,
            total_units: 7,
            active_workspaces: 5,
            active_projects: 10,
            pending_invitations: 1,
            unowned_count: 3,
            capacity: {
              window_start: '2026-12-19',
              window_end: '2026-12-25',
              available_hours: 1000,
              planned_hours: 620,
              remaining_hours: 380,
              over_allocated_count: 2,
              utilization_ratio: 0.62,
            },
          },
          exceptions: [
            {
              id: 'exc-1',
              kind: 'unowned_assets',
              count: 3,
              severity: 'warning',
              titleKey: 'org.exc.unownedAssets',
              to: '/organization/responsibilities?filter=unowned',
              entityIds: ['asset-15'],
            },
          ],
          recent_events: [],
          can_edit: true,
        })
      }
      return mockResponse({})
    })

    renderWithShell(<OrganizationOverviewPage />)
    expect(await screen.findByText('پژوهشکده آزمایشی')).toBeInTheDocument()
    expect(screen.getByText(i18n.t('org.exc.unownedAssets'))).toBeInTheDocument()
  })

  it('supports search and quick InspectorPanel on PeopleDirectoryPage', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/_preview/org/teams')) {
        return mockResponse({ items: [{ id: 't1', name: 'تیم داده', status: 'active' }], units: [], can_manage: true })
      }
      if (url.includes('/_preview/org/people')) {
        return mockResponse({
          items: [
            {
              id: 'usr-02',
              display_name: 'سارا محمدی',
              email: 'sara@example.invalid',
              title: 'معمار داده',
              active: true,
              read_only: false,
              team_ids: ['t1'],
              primary_team_id: 't1',
              primary_team_name: 'تیم داده',
              org_unit_id: 'u1',
              org_unit_name: 'حاکمیت',
              workspace_ids: ['ws-1'],
              roles: ['steward'],
              primary_role_label: 'مباشر داده',
              active_project_count: 2,
              project_ids: ['p1'],
              responsibility_count: 3,
              skills: [{ id: 's1', name: 'کیفیت داده', proficiency: 'lead', verification: 'verified' }],
              capacity: {
                userId: 'usr-02',
                windowStart: '2026-12-19',
                windowEnd: '2026-12-25',
                workingDaysCount: 5,
                baseCapacityHours: 40,
                unavailableHours: 0,
                availableCapacityHours: 40,
                plannedAllocationHours: 32,
                remainingCapacityHours: 8,
                overAllocationHours: 0,
                utilizationRatio: 0.8,
                hasUnknownEffort: false,
                unknownEffortTaskCount: 0,
                status: 'balanced',
              },
              handover_status: 'none',
              joined_at: '2026-01-01T00:00:00Z',
              last_activity_at: null,
            },
          ],
          total: 1,
          window: { start: '2026-12-19', end: '2026-12-25' },
          permissions: {
            can_manage_org: true,
            can_manage_teams: true,
            can_manage_access: true,
            can_manage_capacity: true,
            can_manage_responsibilities: true,
            show_email: true,
          },
          external_contacts: [],
        })
      }
      return mockResponse({})
    })

    renderWithShell(<PeopleDirectoryPage />, '/organization/people')
    expect(await screen.findByText('سارا محمدی')).toBeInTheDocument()

    const inspectBtn = screen.getByRole('button', { name: /سارا محمدی/ })
    fireEvent.click(inspectBtn)
    await waitFor(() => {
      expect(screen.getByRole('dialog')).toBeInTheDocument()
    })
  })

  it('switches OrgStructurePage to accessible tree fallback', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() =>
      mockResponse({
        organization: { id: 'org-1', name: 'سازمان نمونه', owner_user_id: 'usr-01' },
        units: [{ id: 'u1', name: 'واحد مهندسی', description: 'توضیح', parentUnitId: null, headUserId: 'usr-01', sortOrder: 1 }],
        teams: [{ id: 't1', name: 'تیم خط پردازش', lead_user_id: 'usr-01', org_unit_id: 'u1', is_cross_unit: false, status: 'active', member_ids: ['usr-01'] }],
        people: [{ id: 'usr-01', display_name: 'مدیر', title: 'راهبر', active: true, team_ids: ['t1'], org_unit_id: 'u1', reports_to_user_id: null }],
      }),
    )

    renderWithShell(<OrgStructurePage />, '/organization/structure')
    expect(await screen.findByRole('button', { name: i18n.t('org.structure.modeTree') })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: i18n.t('org.structure.modeTree') }))
    expect(await screen.findByRole('tree')).toBeInTheDocument()
    expect(screen.getByText('واحد مهندسی')).toBeInTheDocument()
  })

  it('renders CapacityPage timeline and AccessManagementPage roles matrix', async () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) => {
      const url = String(input)
      if (url.includes('/_preview/org/capacity')) {
        return mockResponse({
          window: { start: '2026-12-19', end: '2026-12-25', span: 7, days: ['2026-12-19', '2026-12-20'], today: '2026-12-20' },
          working_days: ['sat', 'sun'],
          holidays: [],
          rows: [],
          teams: [],
          projects: [],
          can_manage: true,
        })
      }
      if (url.includes('/_preview/org/access')) {
        return mockResponse({
          roles: [
            {
              id: 'org_admin',
              name: 'مدیر سازمان',
              englishName: 'Org Admin',
              description: '',
              scope: 'organization',
              origin: 'built_in',
              operations: ['view', 'manage_access'],
              restrictions: [],
              isAdminRole: true,
              isExternal: false,
              member_count: 1,
            },
          ],
          effective_reports: [],
          invitations: [],
          workspaces: [],
          teams: [],
          can_manage: true,
        })
      }
      return mockResponse({})
    })

    const { unmount } = renderWithShell(<CapacityPage />, '/organization/capacity')
    expect(await screen.findByText(i18n.t('org.capacity.title'))).toBeInTheDocument()
    unmount()

    renderWithShell(<AccessManagementPage />, '/organization/access')
    const matches = await screen.findAllByText('مدیر سازمان')
    expect(matches.length).toBeGreaterThanOrEqual(1)
  })
})
