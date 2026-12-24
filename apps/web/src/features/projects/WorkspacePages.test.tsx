import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { ProjectPage, WorkspacePage } from './WorkspacePages'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderWorkspaceRoute(path: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/workspaces" element={<WorkspacePage />} />
          <Route path="/workspaces/:workspaceId" element={<WorkspacePage />} />
          <Route path="/workspaces/:workspaceId/projects/:projectId" element={<ProjectPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('WorkspacePages', () => {
  const workspaces = [
    { id: 'w-1', name: 'Climate Research', description: 'Atmospheric datasets', status: 'active' },
    { id: 'w-2', name: 'Urban Mobility', description: 'Transit feeds', status: 'active' },
    { id: 'w-3', name: 'Legacy Archive', description: null, status: 'archived' },
  ]
  const projects = [
    { id: 'p-1', workspace_id: 'w-1', name: 'Sensors 2026', description: 'City stations', status: 'active' },
  ]
  const members = [
    { id: 'u-1', display_name: 'Ariana Rahimi', email: 'ariana@dataris.local', role: 'workspace_admin' },
  ]
  const candidates = [
    { id: 'cand-9', name: 'Satellite Imagery', description: 'Sentinel scenes' },
  ]

  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'

        if (url.endsWith('/workspaces') && method === 'GET') {
          return jsonResponse({ items: workspaces })
        }
        if (url.endsWith('/workspaces/w-1') && method === 'GET') {
          return jsonResponse(workspaces[0])
        }
        if (url.endsWith('/workspaces/w-1') && method === 'PATCH') {
          const payload = JSON.parse(String(init?.body ?? '{}')) as { name?: string; description?: string | null }
          return jsonResponse({ ...workspaces[0], ...payload })
        }
        if (url.endsWith('/workspaces/w-1/archive') && method === 'POST') {
          return jsonResponse({ ...workspaces[0], status: 'archived' })
        }
        if (url.endsWith('/workspaces/w-1/projects') && method === 'GET') {
          return jsonResponse({ items: projects })
        }
        if (url.endsWith('/workspaces/w-1/permissions') && method === 'GET') {
          return jsonResponse({
            permissions: ['project:create', 'project:associate', 'workspace:members'],
          })
        }
        if (url.endsWith('/workspaces/w-1/registry-project-candidates') && method === 'GET') {
          return jsonResponse({ items: candidates })
        }
        if (url.endsWith('/workspaces/w-1/members') && method === 'GET') {
          return jsonResponse({ items: members })
        }
        if (url.endsWith('/workspaces/w-1/projects/p-1') && method === 'GET') {
          return jsonResponse(projects[0])
        }
        if (url.endsWith('/workspaces/w-1/projects/p-1/permissions') && method === 'GET') {
          return jsonResponse({
            permissions: ['project:update', 'project:archive', 'project:members'],
          })
        }
        if (url.endsWith('/workspaces/w-1/projects/p-1/members') && method === 'GET') {
          return jsonResponse({
            items: [{ id: 'u-2', display_name: 'Nima Karimi', email: 'nima@dataris.local', role: 'project_member' }],
          })
        }
        return jsonResponse({ items: [] })
      }),
    )
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
  })

  it('renders workspaces gallery plates, filters by search, and opens the create modal', async () => {
    renderWorkspaceRoute('/workspaces')
    expect(await screen.findByText('Climate Research')).toBeInTheDocument()
    expect(screen.getByText('Urban Mobility')).toBeInTheDocument()
    expect(screen.queryByText('Legacy Archive')).not.toBeInTheDocument()
    expect(document.querySelector('main')).toBeNull()

    fireEvent.change(screen.getByRole('searchbox', { name: /Search workspaces/i }), {
      target: { value: 'Urban' },
    })
    expect(screen.queryByText('Climate Research')).not.toBeInTheDocument()
    expect(screen.getByText('Urban Mobility')).toBeInTheDocument()

    fireEvent.change(screen.getByRole('searchbox', { name: /Search workspaces/i }), {
      target: { value: '' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Archived' }))
    expect(await screen.findByText('Legacy Archive')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Create workspace/i }))
    expect(await screen.findByRole('dialog')).toBeInTheDocument()
  })

  it('shows workspace tabs, localized role labels, real associate candidate name, and real settings PATCH/archive actions', async () => {
    renderWorkspaceRoute('/workspaces/w-1')
    expect(await screen.findByRole('heading', { name: 'Climate Research' })).toBeInTheDocument()
    expect(await screen.findByText('Sensors 2026')).toBeInTheDocument()

    fireEvent.click(await screen.findByRole('button', { name: /Associate project/i }))
    const assocDialog = await screen.findByRole('dialog')
    const select = within(assocDialog).getByRole('combobox')
    await waitFor(() => expect(within(assocDialog).getByRole('option', { name: /Satellite Imagery/i })).toBeInTheDocument())
    fireEvent.change(select, { target: { value: 'cand-9' } })
    const nameInput = within(assocDialog).getByRole('textbox')
    expect(nameInput).toHaveValue('Satellite Imagery')
    fireEvent.keyDown(window, { key: 'Escape' })

    fireEvent.click(screen.getByRole('tab', { name: /Members/i }))
    expect(await screen.findByText('Ariana Rahimi')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Workspace admin' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Settings/i }))
    const wsNameInput = await screen.findByLabelText(/Workspace name/i)
    fireEvent.change(wsNameInput, { target: { value: 'Climate Lab' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith(
        expect.stringContaining('/workspaces/w-1'),
        expect.objectContaining({ method: 'PATCH' }),
      )
    })

    fireEvent.click(screen.getByRole('button', { name: 'Archive workspace' }))
    const confirmDialog = await screen.findByRole('alertdialog')
    fireEvent.click(within(confirmDialog).getByRole('button', { name: 'Archive workspace' }))
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith(
        expect.stringContaining('/workspaces/w-1/archive'),
        expect.objectContaining({ method: 'POST' }),
      )
    })
  })

  it('separates project overview lifecycle tiles from members and settings without nested main', async () => {
    renderWorkspaceRoute('/workspaces/w-1/projects/p-1')
    expect(await screen.findByRole('heading', { name: 'Sensors 2026' })).toBeInTheDocument()
    expect(document.querySelector('main')).toBeNull()
    expect(screen.getByRole('link', { name: /Catalog/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Pipelines/i })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Data products/i })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Members/i }))
    expect(await screen.findByText('Nima Karimi')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('tab', { name: /Settings/i }))
    expect(await screen.findByRole('button', { name: 'Archive project' })).toBeInTheDocument()
  })
})
