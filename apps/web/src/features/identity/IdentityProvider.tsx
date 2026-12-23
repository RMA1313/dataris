import { useMemo } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Navigate, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'

import type { components } from '../../api/schema'
import { apiRequest, ApiError } from '../../shared/api/http'
import { IdentityContext, type IdentityContextValue, type User } from './identity-context'

type LogoutResponse = components['schemas']['LogoutResponse']

async function fetchUser(): Promise<User> {
  try {
    return await apiRequest<User>('/auth/me')
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      throw new Error('unauthenticated', { cause: error })
    }
    throw new Error('identity_unavailable', { cause: error })
  }
}

export function IdentityProvider({ children }: { children: React.ReactNode }) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const identity = useQuery({ queryKey: ['identity'], queryFn: fetchUser, retry: false, staleTime: 30_000 })
  const value = useMemo<IdentityContextValue>(() => ({
    user: identity.data ?? null,
    loading: identity.isPending,
    error: Boolean(identity.error && identity.error.message !== 'unauthenticated'),
    signOut: async () => {
      await apiRequest<LogoutResponse>('/auth/logout', { method: 'POST', allowEmpty: true })
      await queryClient.clear()
      navigate('/sign-in', { replace: true })
    },
  }), [identity.data, identity.error, identity.isPending, navigate, queryClient])
  if (identity.isError && identity.error?.message === 'unauthenticated') return <Navigate to={`/sign-in?next=${encodeURIComponent(window.location.pathname)}`} replace />
  if (identity.isPending) return <main className="identity-page"><div className="loading-panel" role="status"><span className="spinner" /><strong>{t('identity.sessionLoading')}</strong></div></main>
  if (identity.isError) return <main className="identity-page"><div className="identity-card" role="alert"><h1>{t('identity.serviceUnavailable')}</h1><p>{t('identity.sessionFailed')}</p><button className="identity-signin" onClick={() => void identity.refetch()}>{t('common.retry')}</button></div></main>
  return <IdentityContext.Provider value={value}>{children}</IdentityContext.Provider>
}


