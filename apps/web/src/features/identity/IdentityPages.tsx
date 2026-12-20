import { useEffect } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { CircleAlert, LogIn, ShieldCheck } from 'lucide-react'
import { useQuery } from '@tanstack/react-query'
import { useTranslation } from 'react-i18next'

export function SignInPage() {
  const { t, i18n } = useTranslation()
  const [params] = useSearchParams()
  const destination = params.get('next')
  const safeDestination = destination?.startsWith('/') && !destination.startsWith('//') && !destination.startsWith('/api/') ? destination : '/overview'
  return <main className="identity-page"><section className="identity-card" aria-labelledby="sign-in-title">
    <img src="/branding/icon.png" alt="" className="identity-logo" />
    <span className="identity-eyebrow">DATARIS WORKBENCH</span><h1 id="sign-in-title">{t('identity.signIn')}</h1>
    <p>{t('identity.intro')}</p>
    {params.has('error') && <div role="alert" className="identity-error"><CircleAlert size={17} />{t('identity.failed')}</div>}
    <a className="identity-signin" href={`/api/v1/auth/login?next=${encodeURIComponent(safeDestination)}&locale=${i18n.language.startsWith('fa') ? 'fa' : 'en'}`}><LogIn size={17} />{t('identity.continue')}</a>
    <div className="identity-trust"><ShieldCheck size={15} /><span>{t('identity.protected')}</span></div>
  </section><footer className="identity-footer">{t('identity.footer')}</footer></main>
}

export function AuthCallbackPage() {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  const failed = params.has('error')
  useEffect(() => {
    if (failed) return
    const destination = params.get('next')
    const safeDestination = destination?.startsWith('/') && !destination.startsWith('//') && !destination.startsWith('/api/') ? destination : '/overview'
    navigate(safeDestination, { replace: true })
  }, [failed, navigate, params])
  return <main className="identity-page"><section className="identity-card" role={failed ? 'alert' : 'status'}><span className={failed ? undefined : 'spinner'} /><h1>{failed ? t('identity.callbackTitle') : t('identity.returning')}</h1><p>{failed ? t('identity.callbackError') : t('identity.completing')}</p></section></main>
}

export function AccessDeniedPage() {
  const { t } = useTranslation()
  return <section className="page-stack access-denied" role="alert"><div className="page-heading"><div className="breadcrumbs"><span>{t('common.workbench')}</span><span aria-hidden="true">/</span><strong>{t('identity.denied')}</strong></div></div><CircleAlert size={27} /><h1>{t('identity.required')}</h1><p>{t('identity.deniedCopy')}</p></section>
}

export function AuthorizationPage() {
  const { t } = useTranslation()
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
  if (access.isPending) return <main className="identity-page"><div role="status" className="loading-panel"><span className="spinner" /><strong>{t('identity.checking')}</strong></div></main>
  if (access.error) return <main className="identity-page"><div role="alert" className="identity-card"><h1>{t('identity.checkUnavailable')}</h1><p>{t('identity.verifyFailed')}</p><button className="identity-signin" onClick={() => void access.refetch()}>{t('common.retry')}</button></div></main>
  return <section className="page-stack access-denied"><div className="page-heading"><div className="breadcrumbs"><span>{t('common.workbench')}</span><span aria-hidden="true">/</span><strong>{t('identity.protectedAccess')}</strong></div></div><h1>{t('identity.confirmed')}</h1><p>{t('identity.confirmedCopy')}</p></section>
}
