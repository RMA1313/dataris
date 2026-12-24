import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../i18n'
import { IdentityContext } from '../../features/identity/identity-context'
import { AppShell } from './AppShell'

function renderShell(path = '/overview') {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <IdentityContext.Provider
        value={{
          user: { id: 'u-1', display_name: 'Ariana Rahimi', email: 'ariana@dataris.local', email_verified: true },
          loading: false,
          error: false,
          signOut: vi.fn(async () => undefined),
        }}
      >
        <MemoryRouter initialEntries={[path]}>
          <Routes>
            <Route element={<AppShell />}>
              <Route path="/overview" element={<div>Overview content</div>} />
              <Route path="/workspaces" element={<div>Workspaces content</div>} />
            </Route>
          </Routes>
        </MemoryRouter>
      </IdentityContext.Provider>
    </QueryClientProvider>,
  )
}

describe('AppShell', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input)
        if (url.includes('/workspaces')) {
          return new Response(JSON.stringify({ items: [{ id: 'w-1', name: 'Core Data' }] }), {
            status: 200,
            headers: { 'Content-Type': 'application/json' },
          })
        }
        return new Response(
          JSON.stringify({
            application: { status: 'available', version: '0.4.0' },
            engine: { version: '2.0', runtime: 'CPython 3.12' },
            database: { status: 'ready' },
            capabilities: {
              identity_provider: 'configured',
              project_data_api: true,
              registry_api: true,
            },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }),
    )
    Object.defineProperty(window, 'matchMedia', {
      writable: true,
      value: vi.fn().mockImplementation((query: string) => ({
        matches: false,
        media: query,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      })),
    })
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('opens and dismisses the profile menu on Escape and outside click', () => {
    renderShell()
    const trigger = screen.getByRole('button', { name: /Ariana Rahimi/i })

    fireEvent.click(trigger)
    expect(screen.getByRole('menu')).toBeInTheDocument()

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()

    fireEvent.click(trigger)
    expect(screen.getByRole('menu')).toBeInTheDocument()

    fireEvent.mouseDown(document.body)
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  })

  it('renders clean sentence-case section label and active nav indicator without decorative version dot', async () => {
    renderShell('/workspaces')
    const sectionLabels = Array.from(document.querySelectorAll('.nav-section-label')).map((el) => el.textContent)
    expect(sectionLabels).toContain('Workspace')
    const workspacesLink = screen.getByRole('link', { name: 'Workspaces' })
    expect(workspacesLink).toHaveClass('active')
    expect(workspacesLink.querySelector('.nav-active-mark')).not.toBeNull()
    expect(document.querySelector('.version-indicator')).toBeNull()
    expect(await screen.findByText('Dataris 0.4.0')).toBeInTheDocument()
  })

  it('keeps sidebar collapse toggle accessible and switches collapsed class', () => {
    renderShell()
    const collapseButton = screen.getByRole('button', { name: /Collapse/i })
    fireEvent.click(collapseButton)
    expect(document.querySelector('.app-frame')).toHaveClass('sidebar-collapsed')
    expect(screen.getByRole('button', { name: /Expand/i })).toBeInTheDocument()
  })
})
