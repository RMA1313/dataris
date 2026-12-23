import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { StatusPage } from './StatusPage'

const sampleStatus = {
  application: { status: 'available' as const, version: '0.1.0' },
  engine: { version: '0.1.0', runtime: 'CPython 3.12' },
  database: { status: 'ready' as const },
  capabilities: {
    identity_provider: 'configuration_required',
    project_data_api: false,
    registry_api: false,
  },
}

const sampleWorkspaces = {
  items: [
    { id: 'ws-1', name: 'Climate Research', description: 'Shared atmospheric series', status: 'active' },
  ],
}

const sampleProjects = {
  items: [
    { id: 'proj-1', workspace_id: 'ws-1', name: 'Station Archive', description: 'Hourly observations', status: 'active' },
  ],
}

function renderHome() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/overview']}>
        <Routes>
          <Route path="/overview" element={<StatusPage />} />
          <Route path="/workspaces/:workspaceId" element={<div>Workspace view</div>} />
          <Route path="/workspaces/:workspaceId/projects/:projectId" element={<div>Project view</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(async () => {
  await i18n.changeLanguage('en')
  vi.stubGlobal('__DATARIS_PREVIEW_MODE__', false)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('Home page (StatusPage)', () => {
  it('prioritizes workspaces and real projects and reveals honest status details on demand', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/workspaces')) {
          return new Response(JSON.stringify(sampleWorkspaces), { status: 200 })
        }
        if (url.endsWith('/api/v1/workspaces/ws-1/projects')) {
          return new Response(JSON.stringify(sampleProjects), { status: 200 })
        }
        if (url.endsWith('/api/v1/status')) {
          return new Response(JSON.stringify(sampleStatus), { status: 200 })
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 })
      }),
    )

    renderHome()
    expect(screen.getByRole('heading', { level: 1, name: 'Home' })).toBeInTheDocument()
    expect(await screen.findByText('Climate Research')).toBeInTheDocument()
    expect(await screen.findByText('Station Archive')).toBeInTheDocument()
    // Identity provider requires configuration, so status must be Needs review (not healthy)
    expect(await screen.findByText('Needs review')).toBeInTheDocument()

    // Progressive disclosure preserves all backend status fields
    expect(screen.queryByText(/CPython 3\.12/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'System details' }))
    expect(await screen.findByText(/CPython 3\.12/)).toBeInTheDocument()
    expect(screen.getByText('Identity provider')).toBeInTheDocument()
    expect(screen.getByText('Configuration required')).toBeInTheDocument()
  })

  it('omits continue-work section when no projects exist and reports disconnected API honestly', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input)
      if (url.endsWith('/api/v1/workspaces')) {
        return new Response(JSON.stringify(sampleWorkspaces), { status: 200 })
      }
      if (url.endsWith('/api/v1/workspaces/ws-1/projects')) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 })
      }
      throw new TypeError('Failed to fetch')
    })
    vi.stubGlobal('fetch', fetchMock)

    renderHome()
    expect(await screen.findByText('Climate Research')).toBeInTheDocument()
    expect(screen.queryByText('Active projects')).not.toBeInTheDocument()
    expect(await screen.findByText('Not connected')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /try again/i }))
    await waitFor(() => {
      const statusCalls = fetchMock.mock.calls.filter(([u]) => String(u).endsWith('/api/v1/status'))
      expect(statusCalls.length).toBeGreaterThanOrEqual(2)
    })
  })

  it('caps the home workspace grid cleanly when many workspaces exist', async () => {
    const manyWorkspaces = {
      items: Array.from({ length: 8 }, (_, index) => ({
        id: `ws-${index + 1}`,
        name: `Research Space ${index + 1}`,
        description: `Description ${index + 1}`,
        status: 'active',
      })),
    }
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/workspaces')) {
          return new Response(JSON.stringify(manyWorkspaces), { status: 200 })
        }
        if (url.endsWith('/api/v1/status')) {
          return new Response(JSON.stringify(sampleStatus), { status: 200 })
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 })
      }),
    )

    renderHome()
    expect(await screen.findByText('Research Space 1')).toBeInTheDocument()
    expect(screen.getByText('Research Space 6')).toBeInTheDocument()
    expect(screen.queryByText('Research Space 7')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: /View all 8 workspaces/i })).toBeInTheDocument()
  })

  it('opens the create workspace dialog and creates a workspace via POST', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input)
      if (url.endsWith('/api/v1/workspaces') && init?.method === 'POST') {
        return new Response(JSON.stringify({ id: 'ws-2', name: 'Energy Lab', description: null }), {
          status: 201,
        })
      }
      if (url.endsWith('/api/v1/workspaces')) {
        return new Response(JSON.stringify({ items: [] }), { status: 200 })
      }
      if (url.endsWith('/api/v1/status')) {
        return new Response(JSON.stringify(sampleStatus), { status: 200 })
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 })
    })
    vi.stubGlobal('fetch', fetchMock)

    renderHome()
    expect(await screen.findByText('No workspaces yet')).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: 'Create workspace' })[0])
    expect(screen.getByRole('dialog')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Workspace name'), { target: { value: 'Energy Lab' } })
    const buttons = screen.getAllByRole('button', { name: 'Create workspace' })
    fireEvent.click(buttons[buttons.length - 1])

    expect(await screen.findByText('Workspace view')).toBeInTheDocument()
  })

  it('shows transparent preview environment wording without claiming operational connection', async () => {
    vi.stubGlobal('__DATARIS_PREVIEW_MODE__', true)
    await i18n.changeLanguage('fa')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.endsWith('/api/v1/workspaces')) {
          return new Response(JSON.stringify(sampleWorkspaces), { status: 200 })
        }
        if (url.endsWith('/api/v1/workspaces/ws-1/projects')) {
          return new Response(JSON.stringify({ items: [] }), { status: 200 })
        }
        return new Response(
          JSON.stringify({
            ...sampleStatus,
            database: { status: 'unavailable' },
          }),
          { status: 200 },
        )
      }),
    )

    renderHome()
    expect(screen.getByRole('heading', { level: 1, name: 'خانه' })).toBeInTheDocument()
    expect(await screen.findByText('محیط پیش‌نمایش؛ داده‌ها نمونه‌اند.')).toBeInTheDocument()
    expect(screen.getByText('این محیط به سامانه عملیاتی متصل نیست.')).toBeInTheDocument()
    expect(screen.queryByText('اتصال به API برقرار است')).not.toBeInTheDocument()
  })
})
