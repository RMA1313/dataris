import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { ProductsPage } from './ProductsPage'

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function renderProducts() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/workspaces/w-1/projects/p-1/products']}>
        <Routes>
          <Route path="/workspaces/:workspaceId/projects/:projectId/products" element={<ProductsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('ProductsPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    const products: { id: string; name: string; license: string | null; status: string }[] = [
      { id: 'prod-1', name: 'Climate Summary', license: 'CC-BY-4.0', status: 'active' },
    ]
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method ?? 'GET'
        if (url.endsWith('/products/capabilities')) {
          return jsonResponse({
            formats: ['bagit', 'frictionless-data-package-v2'],
            publication: ['local_archive'],
            s3_publication: false,
          })
        }
        if (url.endsWith('/products') && method === 'GET') {
          return jsonResponse({ items: products })
        }
        if (url.endsWith('/products') && method === 'POST') {
          const payload = JSON.parse(String(init?.body ?? '{}')) as { name: string; license: string | null }
          const created = { id: 'prod-2', name: payload.name, license: payload.license, status: 'active' }
          products.push(created)
          return jsonResponse(created, 201)
        }
        if (url.endsWith('/products/prod-1') && method === 'DELETE') {
          return jsonResponse({ id: 'prod-1', status: 'archived' })
        }
        if (url.endsWith('/publications')) {
          return jsonResponse({ items: [] })
        }
        return jsonResponse({ items: [] })
      }),
    )
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('displays capability notice showing S3 publication gated and creates/archives products', async () => {
    renderProducts()
    expect(await screen.findByText(/bagit, frictionless-data-package-v2/)).toBeInTheDocument()
    expect(screen.getByText(/S3/i)).toBeInTheDocument()
    expect(await screen.findByText('Climate Summary')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('Product name'), { target: { value: 'Regional Index' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create product' }))
    expect(await screen.findByText('Saved · Regional Index')).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: 'Archive' })[0])
    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Archive' }).at(-1)!)

    await waitFor(() => {
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    })
  })

  it('shows honest publication dispatch notice on publications tab', async () => {
    renderProducts()
    fireEvent.click(await screen.findByRole('button', { name: /Publications/i }))
    expect(await screen.findByText(/Publication dispatch depends on backend worker/i)).toBeInTheDocument()
  })
})
