import { Component, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import i18n from '../i18n'
import { Button } from './Button'

export function RouteLoadingFallback() {
  const { t } = useTranslation()
  return (
    <div className="route-loading" role="status" aria-live="polite">
      <span className="spinner" aria-hidden="true" />
      <span>{t('common.loading')}</span>
    </div>
  )
}

type ErrorBoundaryState = { hasError: boolean }

export class RouteErrorBoundary extends Component<{ children: ReactNode }, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false }

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="page-canvas page-canvas-narrow">
          <div className="notice notice-error" role="alert">
            <p>{i18n.t('common.requestFailed')}</p>
            <Button
              type="button"
              variant="secondary"
              onClick={() => {
                this.setState({ hasError: false })
                window.location.reload()
              }}
            >
              {i18n.t('common.retry')}
            </Button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}
