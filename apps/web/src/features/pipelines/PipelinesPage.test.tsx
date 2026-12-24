import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { PipelinesPage } from './PipelinesPage'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderPipelines() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w-1/projects/p-1/pipelines']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/pipelines" element={<PipelinesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('PipelinesPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    const pipelines = [
      { id: 'pipe-1', name: 'Ingest climate', description: 'Main DAG', revision: 1 },
    ]
    const runs = [
      { id: 'run-1', run_id: 'run-1', pipeline_id: 'pipe-1', status: 'running', created_at: '2026-01-01T00:00:00Z' },
    ]
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url.endsWith('/pipelines/capabilities')) {
          return jsonResponse({
            nodes: ['source', 'transform'],
            limits: { nodes: 200, edges: 500 },
            planning_side_effects: false,
          })
        }
        if (url.endsWith('/pipelines/validate') && method === 'POST') {
          return jsonResponse({ valid: true })
        }
        if (url.endsWith('/pipelines') && method === 'GET') {
          return jsonResponse({ items: pipelines })
        }
        if (url.endsWith('/pipelines') && method === 'POST') {
          const payload = JSON.parse(String(init?.body ?? '{}')) as { name: string }
          const created = { id: 'pipe-2', name: payload.name, description: '', revision: 1 }
          pipelines.push(created)
          return jsonResponse(created, 201)
        }
        if (url.endsWith('/pipeline-runs') && method === 'GET') {
          return jsonResponse({ items: runs })
        }
        if (url.endsWith('/pipeline-runs/run-1/cancel') && method === 'POST') {
          return jsonResponse({ id: 'run-1', status: 'cancelled' })
        }
        return jsonResponse({ items: [] })
      }),
    )
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('shows capabilities, validates, and creates a pipeline definition', async () => {
    renderPipelines()
    expect(await screen.findByText('Ingest climate')).toBeInTheDocument()
    expect(await screen.findByText(/200/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Validate definition' }))
    expect(await screen.findByText('Pipeline definition is valid.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Pipeline name'), { target: { value: 'Daily silver' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create pipeline' }))
    expect(await screen.findByText(/Daily silver \(r1\)/)).toBeInTheDocument()
  })

  it('lists pipeline runs and confirms cancellation', async () => {
    renderPipelines()
    fireEvent.click(await screen.findByRole('button', { name: /Runs \(1\)/i }))
    expect(await screen.findByText('run-1')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Cancel run' }))
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Cancel run' })[1])

    await waitFor(() => {
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    })
  })
})
