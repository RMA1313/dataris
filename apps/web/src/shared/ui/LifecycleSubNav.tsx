import { useTranslation } from 'react-i18next'
import { SubNav } from './SubNav'

export function ProcessingSubNav({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const { t } = useTranslation()
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return (
    <SubNav
      ariaLabel={t('navigation.processing')}
      items={[
        { to: `${base}/pipelines`, label: t('navigation.pipelines'), end: true },
        { to: `${base}/transformations`, label: t('navigation.transformations') },
        { to: `${base}/gold-studio`, label: t('navigation.goldStudio') },
        { to: `${base}/schedules`, label: t('navigation.schedules') },
      ]}
    />
  )
}

export function OperationsSubNav({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const { t } = useTranslation()
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return (
    <SubNav
      ariaLabel={t('navigation.operations')}
      items={[
        { to: `${base}/operations`, label: t('navigation.runs'), end: true },
        { to: `${base}/crawls`, label: t('navigation.crawlResults') },
      ]}
    />
  )
}
