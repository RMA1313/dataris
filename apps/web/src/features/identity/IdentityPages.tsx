import { useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { CircleAlert, LogIn, ShieldCheck } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'

export function SignInPage() {
  const [params] = useSearchParams()
  const destination = params.get('next')
  const safeDestination = destination?.startsWith('/') && !destination.startsWith('//') && !destination.startsWith('/api/') ? destination : '/overview'
  return <main className="identity-page"><section className="identity-card" aria-labelledby="sign-in-title">
    <img src="/branding/icon.png" alt="" className="identity-logo" />
    <span className="identity-eyebrow">DATARIS WORKBENCH</span><h1 id="sign-in-title">Sign in to Dataris</h1>
    <p>Use your organization’s identity provider to access your engineering workspace.</p>
    {params.has('error') && <div role="alert" className="identity-error"><CircleAlert size={17} />Sign-in could not be completed. Please try again.</div>}
    <a className="identity-signin" href={`/api/v1/auth/login?next=${encodeURIComponent(safeDestination)}`}><LogIn size={17} />Continue with your identity provider</a>
    <div className="identity-trust"><ShieldCheck size={15} /><span>Protected by your configured identity provider</span></div>
  </section><footer className="identity-footer">Dataris · Secure application access</footer></main>
}

export function AuthCallbackPage() {
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const failed = params.has('error')
  useEffect(() => {
    if (failed) return
    const destination = params.get('next')
    const safeDestination = destination?.startsWith('/') && !destination.startsWith('//') && !destination.startsWith('/api/') ? destination : '/overview'
    navigate(safeDestination, { replace: true })
  }, [failed, navigate, params])
  return <main className="identity-page"><section className="identity-card" role={failed ? 'alert' : 'status'}><span className={failed ? undefined : 'spinner'} /><h1>{failed ? 'Sign-in was not completed' : 'Returning to Dataris'}</h1><p>{failed ? 'Please try again through your identity provider.' : 'Completing secure sign-in…'}</p></section></main>
}

export function AccessDeniedPage() {
  return <section className="page-stack access-denied" role="alert"><div className="page-heading"><div className="breadcrumbs"><span>Workbench</span><span aria-hidden="true">/</span><strong>Access denied</strong></div></div><CircleAlert size={27} /><h1>Permission required</h1><p>Your signed-in account does not have permission to access this resource.</p></section>
}

export function AuthorizationPage() {
  const access = useQuery({
    queryKey: ['authorization-probe'],
    queryFn: async () => {
      const response = await fetch('/api/v1/auth/protected', { credentials: 'same-origin' })
      if (response.status === 403) throw new Error('denied')
      if (response.status === 401) throw new Error('unauthenticated')
      if (!response.ok) throw new Error('unavailable')
      return response.json() as Promise<{ authorized: boolean }>
    },
    retry: false,
  })
  if (access.error?.message === 'denied') return <AccessDeniedPage />
  if (access.isPending) return <main className="identity-page"><div role="status" className="loading-panel"><span className="spinner" /><strong>Checking your current access…</strong></div></main>
  if (access.error) return <main className="identity-page"><div role="alert" className="identity-card"><h1>Access check unavailable</h1><p>We could not verify your permission. Try again.</p><button className="identity-signin" onClick={() => void access.refetch()}>Try again</button></div></main>
  return <section className="page-stack access-denied"><div className="page-heading"><div className="breadcrumbs"><span>Workbench</span><span aria-hidden="true">/</span><strong>Protected access</strong></div></div><h1>Protected access confirmed</h1><p>This endpoint allowed your request using your current persisted application permissions.</p></section>
}
