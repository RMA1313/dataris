import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useTranslation } from 'react-i18next'
import { useIdentity } from '../identity/identity-context'
import { isPreviewMode } from '../../shared/runtime'
import { PageContainer } from '../../shared/ui/PageContainer'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SectionTabs, type SectionTabItem } from '../../shared/ui/SectionTabs'
import { PermissionDeniedState, UnavailableState } from '../../shared/ui/StateViews'
import { IS_PREVIEW_BUILD } from './organization-api'
import type { LayoutFamily } from '../../shared/navigation/registry'

function isExternalIdentity(user: unknown): boolean {
  const meta = user as { audience?: string; experience_profile?: string } | null
  return meta?.audience === 'external' || meta?.experience_profile === 'E07'
}

function variantToFamily(variant: 'reading' | 'wide' | 'full'): LayoutFamily {
  if (variant === 'reading') return 'editorial'
  if (variant === 'full') return 'workspace-full'
  return 'dense'
}

type OrgTabId =
  | 'overview'
  | 'people'
  | 'teams'
  | 'structure'
  | 'skills'
  | 'capacity'
  | 'responsibilities'
  | 'access'

const ORG_TAB_PATHS: Record<OrgTabId, string> = {
  overview: '/organization',
  people: '/organization/people',
  teams: '/organization/teams',
  structure: '/organization/structure',
  skills: '/organization/skills',
  capacity: '/organization/capacity',
  responsibilities: '/organization/responsibilities',
  access: '/organization/access',
}

function resolveActiveTab(pathname: string): OrgTabId {
  if (pathname.startsWith('/organization/people')) return 'people'
  if (pathname.startsWith('/organization/teams')) return 'teams'
  if (pathname.startsWith('/organization/structure')) return 'structure'
  if (pathname.startsWith('/organization/skills')) return 'skills'
  if (pathname.startsWith('/organization/capacity')) return 'capacity'
  if (pathname.startsWith('/organization/responsibilities')) return 'responsibilities'
  if (pathname.startsWith('/organization/access')) return 'access'
  return 'overview'
}

export function OrganizationLayout({
  title,
  description,
  meta,
  actions,
  variant = 'wide',
  hideTabs = false,
  children,
}: {
  title?: ReactNode
  description?: ReactNode
  meta?: ReactNode
  actions?: ReactNode
  variant?: 'reading' | 'wide' | 'full'
  hideTabs?: boolean
  children: ReactNode
}) {
  const { t } = useTranslation()
  const location = useLocation()
  const navigate = useNavigate()
  const { user } = useIdentity()

  const activeTab = resolveActiveTab(location.pathname)
  const isExternal = isExternalIdentity(user)
  const canUsePreview = IS_PREVIEW_BUILD && isPreviewMode()

  const tabs: SectionTabItem<OrgTabId>[] = [
    { id: 'overview', label: t('org.tabs.overview') },
    { id: 'people', label: t('org.tabs.people') },
    { id: 'teams', label: t('org.tabs.teams') },
    { id: 'structure', label: t('org.tabs.structure') },
    { id: 'skills', label: t('org.tabs.skills') },
    { id: 'capacity', label: t('org.tabs.capacity') },
    { id: 'responsibilities', label: t('org.tabs.responsibilities') },
    { id: 'access', label: t('org.tabs.access') },
  ]

  if (isExternal) {
    return (
      <PageContainer family="editorial">
        <PageHeader title={t('navigation.organization')} />
        <PermissionDeniedState
          title={t('org.states.restrictedTitle')}
          description={t('org.states.restrictedDesc')}
        />
      </PageContainer>
    )
  }

  if (!canUsePreview) {
    return (
      <PageContainer family="editorial">
        <PageHeader
          title={t('navigation.organization')}
          description={t('org.overview.subtitle')}
        />
        <UnavailableState
          title={t('org.states.connectedTitle')}
          description={t('org.states.connectedDesc')}
        />
      </PageContainer>
    )
  }

  return (
    <PageContainer family={variantToFamily(variant)} className="org-page">
      {!hideTabs && (
        <div className="org-tabs-strip">
          <SectionTabs
            items={tabs}
            activeId={activeTab}
            onChange={(id) => navigate(ORG_TAB_PATHS[id])}
            ariaLabel={t('navigation.organization')}
          />
        </div>
      )}
      {(title || actions) && (
        <PageHeader
          title={title ?? t('navigation.organization')}
          description={description}
          meta={meta}
          actions={actions}
        />
      )}
      {children}
    </PageContainer>
  )
}

export function useCanLoadOrgPreview(): boolean {
  const { user } = useIdentity()
  const isExternal = isExternalIdentity(user)
  return IS_PREVIEW_BUILD && isPreviewMode() && !isExternal
}
