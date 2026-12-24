import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import i18n from '../../shared/i18n'
import { AdminPage } from './AdminPage'

describe('AdminPage', () => {
  beforeEach(async () => {
    await i18n.changeLanguage('en')
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify({ status: 'assigned' }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      })),
    )
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('requires confirmation before granting platform admin role and shows honest no-directory copy', async () => {
    const client = new QueryClient()
    render(
      <QueryClientProvider client={client}>
        <AdminPage />
      </QueryClientProvider>,
    )

    expect(screen.getByText(/does not expose a global user directory/i)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText(/Target user ID/i), {
      target: { value: '00000000-0000-4000-8000-000000000099' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Grant platform admin' }))

    expect(screen.getByRole('alertdialog')).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: 'Grant platform admin' })[1])

    await waitFor(() => {
      expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    })
    expect(await screen.findByText(/role assigned/i)).toBeInTheDocument()
    expect(fetch).toHaveBeenCalledWith(
      '/api/v1/admin/users/00000000-0000-4000-8000-000000000099/roles',
      expect.objectContaining({ method: 'POST' }),
    )
  })
})
