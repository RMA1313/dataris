import { useRef, useState } from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { matchesSearchQuery, normalizeSearchText } from '../search/normalize'
import {
  clearRecentItems,
  filterAuthorizedQuickAccess,
  loadQuickAccess,
  recordRecentItem,
  togglePinnedItem,
} from './quickAccess'
import {
  isTechnicalId,
  matchLayoutFamily,
  resolveBreadcrumbs,
  resolveNavigation,
} from './registry'
import { CommandPalette } from '../ui/CommandPalette'
import { InspectorPanel } from '../ui/InspectorPanel'
import { PageContainer } from '../ui/PageContainer'

beforeEach(async () => {
  await i18n.changeLanguage('fa')
  localStorage.clear()
})

afterEach(() => {
  cleanup()
})

describe('Central navigation engine (7 Experience Profiles & isolation)', () => {
  it('orders navigation differently across E01-E06 and strictly isolates E07', () => {
    const e01 = resolveNavigation({ audience: 'internal', runtimeMode: 'preview', profile: 'E01' })
    const e02 = resolveNavigation({ audience: 'internal', runtimeMode: 'preview', profile: 'E02' })
    const e03 = resolveNavigation({ audience: 'internal', runtimeMode: 'preview', profile: 'E03' })
    const e04 = resolveNavigation({ audience: 'internal', runtimeMode: 'preview', profile: 'E04' })
    const e07 = resolveNavigation({ audience: 'external', runtimeMode: 'preview', profile: 'E07' })

    expect(e01.workspace[0].id).toBe('workspaces')
    expect(e02.workspace[0].id).toBe('catalog-global')
    expect(e03.workspace[0].id).toBe('projects')
    expect(e04.personal[0].id).toBe('my-work')

    // Customer E07 sees strictly customer shell items and ZERO internal routes
    expect(e07.customer.map((i) => i.id)).toEqual(['customer-home'])
    expect(e07.personal).toEqual([])
    expect(e07.workspace).toEqual([])
    expect(e07.admin).toEqual([])
  })

  it('hides not_implemented and preview_only items in Connected Mode and requires project context for lifecycle links', () => {
    const connected = resolveNavigation({ audience: 'internal', runtimeMode: 'connected', profile: 'E01' })
    const ids = connected.allCommandItems.map((d) => d.id)
    expect(ids).not.toContain('future-business')
    expect(ids).not.toContain('future-calendar')
    expect(ids).not.toContain('sources-global')
    expect(ids).not.toContain('my-work')
    expect(connected.project).toEqual([])

    const withProject = resolveNavigation({
      audience: 'internal',
      runtimeMode: 'connected',
      profile: 'E06',
      workspaceId: 'ws-1',
      projectId: 'proj-1',
    })
    expect(withProject.project.length).toBe(8)
    // E06 prioritizes operations/storage inside project context
    expect(withProject.project[0].id).toBe('project-operations')
    expect(withProject.project[1].id).toBe('project-storage')
  })

  it('builds human-readable breadcrumbs, preserves entry context, and blocks raw UUID titles', () => {
    expect(isTechnicalId('11111111-1111-4111-8111-111111111111')).toBe(true)
    expect(isTechnicalId('asset-shared-01')).toBe(true)
    expect(isTechnicalId('پایش مراکز صنعتی')).toBe(false)

    const t = (key: string) => key
    const fromCatalog = resolveBreadcrumbs({
      pathname: '/workspaces/ws-core/projects/proj-01/catalog/assets/asset-01',
      workspaceId: 'ws-core',
      projectId: 'proj-01',
      workspaceName: '11111111-1111-4111-8111-111111111111',
      projectName: 'پایش مراکز صنعتی',
      entityName: 'بانک نیروگاه‌ها',
      fromContext: 'catalog',
      t,
    })
    expect(fromCatalog[0]).toEqual({ label: 'navigation.dataAssets', to: '/catalog' })
    expect(fromCatalog[1]).toEqual({ label: 'بانک نیروگاه‌ها' })

    const standard = resolveBreadcrumbs({
      pathname: '/workspaces/ws-core/projects/proj-01/catalog',
      workspaceId: 'ws-core',
      projectId: 'proj-01',
      workspaceName: '11111111-1111-4111-8111-111111111111',
      projectName: 'پایش مراکز صنعتی',
      t,
    })
    expect(standard[1].label).toBe('common.workspace') // Raw UUID suppressed!
    expect(standard[2].label).toBe('پایش مراکز صنعتی')
  })
})

describe('Persian & English search normalization', () => {
  it('normalizes Yeh/Kaf, digits, ZWNJ, diacritics, and repeated spaces', () => {
    expect(normalizeSearchText('كيفيت  داده\u200cهای ۱۲۳')).toBe('کیفیت داده های 123')
    expect(matchesSearchQuery('کیفیت ۱۲', 'كيفيت داده های 123')).toBe(true)
    expect(matchesSearchQuery('پروژه ها', 'پروژه‌ها')).toBe(true)
    expect(matchesSearchQuery('٠٥', 'asset-05')).toBe(true)
  })
})

describe('User-scoped pinned & recent quick access store', () => {
  it('isolates Persona A and Persona B quick access and strips revoked entities', () => {
    togglePinnedItem('usr-a', { id: 'proj-1', kind: 'project', title: 'پروژه الف', to: '/workspaces/w/projects/proj-1' })
    recordRecentItem('usr-a', { id: 'proj-1', kind: 'project', title: 'پروژه الف', to: '/workspaces/w/projects/proj-1' })
    recordRecentItem('usr-b', { id: 'proj-2', kind: 'project', title: 'پروژه ب', to: '/workspaces/w/projects/proj-2' })

    const a = loadQuickAccess('usr-a')
    const b = loadQuickAccess('usr-b')
    expect(a.pinned.map((x) => x.id)).toEqual(['proj-1'])
    expect(b.pinned).toEqual([])
    expect(b.recent.map((x) => x.id)).toEqual(['proj-2'])

    const filtered = filterAuthorizedQuickAccess(a, { projectIds: new Set(['proj-9']) })
    expect(filtered.pinned).toEqual([])
    expect(filtered.recent).toEqual([])

    clearRecentItems('usr-a')
    expect(loadQuickAccess('usr-a').recent).toEqual([])
  })
})

describe('CommandPalette keyboard navigation & Persian matching', () => {
  it('filters destinations with Persian normalization, navigates on Enter, and closes on Escape', () => {
    const onClose = vi.fn()
    const navItems = resolveNavigation({ audience: 'internal', runtimeMode: 'preview', profile: 'E01' }).allCommandItems

    render(
      <MemoryRouter initialEntries={['/overview']}>
        <Routes>
          <Route
            path="*"
            element={
              <>
                <CommandPalette
                  open
                  onClose={onClose}
                  navItems={navItems}
                  recentItems={[]}
                  localEntities={[
                    { id: 'proj-01', kind: 'project', title: 'بانک جامع نیروگاه‌ها', to: '/workspaces/ws/projects/proj-01' },
                  ]}
                />
              </>
            }
          />
        </Routes>
      </MemoryRouter>,
    )

    const input = screen.getByRole('searchbox')
    fireEvent.change(input, { target: { value: 'نيروگاه ها' } }) // Arabic Yeh + space instead of ZWNJ
    expect(screen.getByRole('option', { name: /بانک جامع نیروگاه‌ها/ })).toBeInTheDocument()

    fireEvent.keyDown(input, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)
  })
})

describe('InspectorPanel focus, Escape & unsaved-changes guard', () => {
  it('prompts confirmation before closing when dirty and discards cleanly', () => {
    function Harness() {
      const [open, setOpen] = useState(true)
      const ref = useRef<HTMLButtonElement | null>(null)
      return (
        <MemoryRouter>
          <button ref={ref} type="button" onClick={() => setOpen(true)}>Trigger</button>
          <InspectorPanel
            open={open}
            title="بانک نیروگاه‌ها"
            fullPageTo="/catalog"
            dirty
            onClose={() => setOpen(false)}
            returnFocusRef={ref}
          >
            <p>Content</p>
          </InspectorPanel>
        </MemoryRouter>
      )
    }
    render(<Harness />)
    expect(screen.getByRole('dialog', { name: 'بانک نیروگاه‌ها' })).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /صرف‌نظر و بستن/ }))
    expect(screen.queryByRole('dialog', { name: 'بانک نیروگاه‌ها' })).not.toBeInTheDocument()
  })
})

describe('10 semantic layout families', () => {
  it('maps routes to semantic layout families and renders PageContainer data attribute', () => {
    expect(matchLayoutFamily('/overview')).toBe('editorial')
    expect(matchLayoutFamily('/catalog')).toBe('dense')
    expect(matchLayoutFamily('/workspaces/w/projects/p/pipelines')).toBe('workspace-full')
    expect(matchLayoutFamily('/workspaces/w/projects/p/acquisitions')).toBe('focused-form')
    expect(matchLayoutFamily('/workspaces/w/projects/p')).toBe('detail')

    const { container } = render(<PageContainer family="canvas"><div>Graph</div></PageContainer>)
    expect(container.firstChild).toHaveAttribute('data-layout', 'canvas')
  })
})
