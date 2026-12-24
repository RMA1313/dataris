import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { QualityPage } from './QualityPage'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderQuality() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w-1/projects/p-1/quality']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/quality" element={<QualityPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('QualityPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    const rules = [
      { id: 'rule-1', name: 'Year required', rule_type: 'required', current_revision: 1 },
    ]
    const ruleSets = [
      { id: 'rs-1', name: 'Core checks', description: 'Baseline', current_revision: 2 },
    ]
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url.endsWith('/quality/capabilities')) {
          return jsonResponse({ items: [{ id: 'required', available: true, scope: 'column' }] })
        }
        if (url.endsWith('/quality/rules') && method === 'GET') {
          return jsonResponse({ items: rules })
        }
        if (url.endsWith('/quality/rules') && method === 'POST') {
          const payload = JSON.parse(String(init?.body ?? '{}')) as { name: string }
          const created = { id: 'rule-2', revision: 1, name: payload.name, rule_type: 'required', current_revision: 1 }
          rules.push(created)
          return jsonResponse({ id: 'rule-2', revision: 1 }, 201)
        }
        if (url.endsWith('/quality/rules/rule-1/archive') && method === 'POST') {
          return jsonResponse({ id: 'rule-1', status: 'archived' })
        }
        if (url.endsWith('/quality/rule-sets/validate') && method === 'POST') {
          return jsonResponse({ valid: true, errors: [] })
        }
        if (url.endsWith('/quality/rule-sets')) {
          return jsonResponse({ items: ruleSets })
        }
        if (url.endsWith('/quality/evaluations') && method === 'GET') {
          return jsonResponse({ items: [] })
        }
        if (url.endsWith('/quality/evaluations') && method === 'POST') {
          return jsonResponse({ id: 'eval-1', status: 'queued' }, 201)
        }
        if (url.endsWith('/quality/acceptance-decisions') && method === 'GET') {
          return jsonResponse({ items: [] })
        }
        if (url.endsWith('/quality/acceptance-decisions') && method === 'POST') {
          return jsonResponse({ id: 'dec-1', decision: 'accept' }, 201)
        }
        if (url.includes('/quality/acceptance-eligibility/')) {
          return jsonResponse({ eligible: true, reasons: [], automatic_decision: false })
        }
        return jsonResponse({ items: [] })
      }),
    )
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('lists rules, creates a new rule, and confirms archiving', async () => {
    renderQuality()
    expect(await screen.findByText('Year required')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Rule name'), { target: { value: 'Month present' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))
    expect(await screen.findByText(/rule-2 \(r1\)/)).toBeInTheDocument()

    const archiveButtons = screen.getAllByRole('button', { name: 'Archive' })
    fireEvent.click(archiveButtons[0])
    const dialog = screen.getByRole('alertdialog')
    expect(dialog).toBeInTheDocument()
    expect(screen.getByText('Archive quality rule?')).toBeInTheDocument()
    const dialogArchive = screen.getAllByRole('button', { name: 'Archive' }).at(-1)!
    fireEvent.click(dialogArchive)

    await waitFor(() => {
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    })
  })

  it('validates rule sets and queues evaluations', async () => {
    renderQuality()
    fireEvent.click(screen.getByRole('button', { name: 'Rule sets' }))
    expect(await screen.findByText('Core checks')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Validate rule set' }))
    expect(await screen.findByText('Rule set definition is valid.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Evaluations' }))
    fireEvent.change(screen.getByLabelText('Asset ID'), { target: { value: 'asset-1' } })
    fireEvent.change(screen.getByLabelText('Rule set'), { target: { value: 'rs-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Run evaluation' }))
    expect(await screen.findByText(/eval-1/)).toBeInTheDocument()
  })

  it('shows manual-only acceptance notice and requires confirmation before submitting', async () => {
    renderQuality()
    fireEvent.click(screen.getByRole('button', { name: 'Acceptance' }))
    expect(await screen.findByText(/Acceptance is never automatic/i)).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Asset ID'), { target: { value: 'asset-1' } })
    fireEvent.change(screen.getByLabelText('Evaluation ID'), { target: { value: 'eval-1' } })
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'Checks verified' } })
    fireEvent.click(screen.getByRole('button', { name: 'Record acceptance decision' }))

    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Record acceptance decision' })[1])

    await waitFor(() => {
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    })
    expect(await screen.findByText(/dec-1/)).toBeInTheDocument()
  })
})
