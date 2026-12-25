import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter } from 'react-router-dom'
import { I18nextProvider } from 'react-i18next'
import i18n from '../../shared/i18n'
import { SourceAtlasSubNav } from './SourceAtlasSubNav'
import { SourceComparePage } from './SourceComparePage'
import { SourceQueuePage } from './SourceQueuePage'
import { SourceMonitoringPage } from './SourceMonitoringPage'
import { SourcePlanningPage } from './SourcePlanningPage'

function wrap(ui: React.ReactElement, initialEntries = ['/sources/compare?ids=src-01,src-05']) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <I18nextProvider i18n={i18n}>
      <QueryClientProvider client={qc}>
        <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
      </QueryClientProvider>
    </I18nextProvider>,
  )
}

describe('FP-06B Source Intelligence UI Modules', () => {
  it('renders SourceAtlasSubNav links cleanly', () => {
    wrap(<SourceAtlasSubNav />, ['/sources/compare'])
    expect(screen.getByText(/اطلس منابع|Atlas/i)).toBeTruthy()
    expect(screen.getByText(/صف بررسی|Review queue/i)).toBeTruthy()
    expect(screen.getByText(/مقایسه منابع|Compare/i)).toBeTruthy()
    expect(screen.getByText(/پایش|Monitoring/i)).toBeTruthy()
    expect(screen.getByText(/برنامه گردآوری|Acquisition plan/i)).toBeTruthy()
  })

  it('renders Connected Mode fallback cleanly on all four FP-06B pages when preview flag is off', () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise(() => {})))
    const { unmount: u1 } = wrap(<SourceComparePage />)
    expect(screen.getByText(/requires preview mode|پیش‌نمایش/i)).toBeTruthy()
    u1()

    const { unmount: u2 } = wrap(<SourceQueuePage />, ['/sources/queue'])
    expect(screen.getByText(/requires preview mode|پیش‌نمایش/i)).toBeTruthy()
    u2()

    const { unmount: u3 } = wrap(<SourceMonitoringPage />, ['/sources/monitoring'])
    expect(screen.getByText(/requires preview mode|پیش‌نمایش/i)).toBeTruthy()
    u3()

    const { unmount: u4 } = wrap(<SourcePlanningPage />, ['/sources/planning'])
    expect(screen.getByText(/requires preview mode|پیش‌نمایش/i)).toBeTruthy()
    u4()
    vi.unstubAllGlobals()
  })
})
