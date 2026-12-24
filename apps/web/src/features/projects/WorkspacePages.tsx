import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import {
  ArrowRight,
  Database,
  Download,
  FolderGit2,
  HardDrive,
  Link2,
  ListChecks,
  Package,
  Plus,
  Search,
  ShieldCheck,
  Trash2,
  UserPlus,
  Workflow,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { apiRequest, isItemsEnvelope } from '../../shared/api/http'
import { formatCount } from '../../shared/format'
import { Button } from '../../shared/ui/Button'
import { ConfirmDialog } from '../../shared/ui/ConfirmDialog'
import { CopyIdButton } from '../../shared/ui/CopyIdButton'
import { Dialog } from '../../shared/ui/Dialog'
import { PageHeader } from '../../shared/ui/PageHeader'
import { SectionTabs } from '../../shared/ui/SectionTabs'
import { EmptyPlate, ErrorNotice, LoadingPlates } from '../../shared/ui/StateViews'
import { WorkspaceMark } from '../../shared/ui/WorkspaceMark'

type Workspace = { id: string; name: string; description: string | null; status: string }
type Project = { id: string; workspace_id: string; name: string; description: string | null; status: string }
type Member = { id: string; display_name: string; email: string | null; role: string }
type Candidate = { id: string; display_name: string; email: string | null }
type StatusFilter = 'active' | 'archived' | 'all'
type WorkspaceTab = 'projects' | 'members' | 'settings'
type ProjectTab = 'overview' | 'members' | 'settings'

function useRoleLabel() {
  const { t } = useTranslation()
  return (role: string) => {
    if (role === 'workspace_admin') return t('workspace.roleWorkspaceAdmin')
    if (role === 'viewer') return t('workspace.roleViewer')
    if (role === 'project_member') return t('workspace.roleProjectMember')
    return role
  }
}

export function WorkspacePage() {
  const { workspaceId } = useParams()
  if (workspaceId) {
    return <WorkspaceDetailView key={workspaceId} workspaceId={workspaceId} />
  }
  return <WorkspacesDirectoryView />
}

/* ==========================================================================
   Workspaces Directory (/workspaces)
   ========================================================================== */

function WorkspacesDirectoryView() {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('active')
  const [createOpen, setCreateOpen] = useState(false)

  const workspaces = useQuery({
    queryKey: ['workspaces'],
    queryFn: () => apiRequest<{ items: Workspace[] }>('/workspaces', { validate: isItemsEnvelope }),
  })

  const allItems = Array.isArray(workspaces.data?.items) ? workspaces.data.items : []
  const normalizedQuery = search.trim().toLowerCase()
  const hasArchived = allItems.some((ws) => ws.status === 'archived')

  const filteredItems = allItems.filter((ws) => {
    if (statusFilter === 'active' && ws.status === 'archived') return false
    if (statusFilter === 'archived' && ws.status !== 'archived') return false
    if (!normalizedQuery) return true
    return (
      ws.name.toLowerCase().includes(normalizedQuery) ||
      (ws.description ?? '').toLowerCase().includes(normalizedQuery)
    )
  })

  const activeCount = allItems.filter((ws) => ws.status !== 'archived').length
  const showToolbar = allItems.length > 2 || hasArchived

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        title={t('navigation.workspaces')}
        meta={
          workspaces.isSuccess && allItems.length > 0
            ? formatCount(activeCount, i18n.language)
            : undefined
        }
        description={t('workspace.choose')}
        actions={
          <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
            <Plus size={15} aria-hidden="true" />
            <span>{t('workspace.createWorkspace')}</span>
          </Button>
        }
      />

      {showToolbar && (
        <div className="toolbar-row">
          <div className="toolbar-search">
            <Search size={14} aria-hidden="true" />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder={t('workspace.searchWorkspaces')}
              aria-label={t('workspace.searchWorkspaces')}
            />
          </div>
          {hasArchived && (
            <div className="segment-filter" role="group" aria-label={t('common.search')}>
              {(['active', 'archived', 'all'] as StatusFilter[]).map((key) => (
                <button
                  key={key}
                  type="button"
                  className={statusFilter === key ? 'segment-btn is-active' : 'segment-btn'}
                  onClick={() => setStatusFilter(key)}
                >
                  {t(key === 'active' ? 'common.active' : key === 'archived' ? 'common.archived' : 'common.all')}
                </button>
              ))}
            </div>
          )}
        </div>
      )}

      {workspaces.isPending ? (
        <LoadingPlates count={3} label={t('workspace.loading')} className="gallery-grid-3" />
      ) : workspaces.isError ? (
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void workspaces.refetch()} />
      ) : allItems.length === 0 ? (
        <EmptyPlate
          title={t('workspace.emptyWorkspacesTitle')}
          description={t('workspace.emptyWorkspacesCopy')}
          glyph={
            <svg width="42" height="42" viewBox="0 0 42 42" fill="none">
              <rect x="6" y="10" width="16" height="16" rx="2.5" stroke="currentColor" strokeWidth="1.4" />
              <rect x="20" y="16" width="16" height="16" rx="2.5" stroke="currentColor" strokeWidth="1.4" strokeDasharray="3 3" />
            </svg>
          }
          action={
            <Button type="button" variant="secondary" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus size={14} aria-hidden="true" />
              <span>{t('workspace.createWorkspace')}</span>
            </Button>
          }
        />
      ) : filteredItems.length === 0 ? (
        <EmptyPlate
          title={t('workspace.noMatches')}
          action={
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => {
                setSearch('')
                setStatusFilter('all')
              }}
            >
              {t('common.clear')}
            </Button>
          }
        />
      ) : (
        <ul
          className={`gallery-grid ${
            filteredItems.length === 1 ? 'is-single' : filteredItems.length >= 3 ? 'is-three' : 'is-two'
          }`}
        >
          {filteredItems.map((item) => (
            <li key={item.id}>
              <Link
                to={`/workspaces/${item.id}`}
                className={`home-plate ${filteredItems.length === 1 ? 'is-featured' : ''}`}
              >
                <div className="home-plate-top">
                  <WorkspaceMark
                    seed={`${item.id}:${item.name}`}
                    size={filteredItems.length === 1 ? 38 : 32}
                    className="home-plate-mark"
                  />
                  <span className="home-plate-arrow" aria-hidden="true">
                    <ArrowRight size={15} className="directional-icon" />
                  </span>
                </div>
                <div className="home-plate-copy">
                  <div className="plate-title-row">
                    <strong className="home-plate-title"><bdi>{item.name}</bdi></strong>
                    {item.status === 'archived' && (
                      <span className="subtle-state-tag">{t('common.archived')}</span>
                    )}
                  </div>
                  {item.description ? (
                    <span className="home-plate-desc">{item.description}</span>
                  ) : (
                    <span className="home-plate-desc plate-desc-muted">{t('common.noDescription')}</span>
                  )}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}

      {createOpen && (
        <CreateEntityDialog
          title={t('workspace.createWorkspace')}
          description={t('workspace.createWorkspaceDesc')}
          nameLabel={t('workspace.workspaceName')}
          submitLabel={t('workspace.createWorkspace')}
          endpoint="/workspaces"
          maxLength={160}
          onClose={() => setCreateOpen(false)}
          onCreated={async (created) => {
            setCreateOpen(false)
            await queryClient.invalidateQueries({ queryKey: ['workspaces'] })
            navigate(`/workspaces/${created.id}`)
          }}
        />
      )}
    </div>
  )
}

/* ==========================================================================
   Workspace Detail View (/workspaces/:workspaceId)
   ========================================================================== */

function WorkspaceDetailView({ workspaceId }: { workspaceId: string }) {
  const { t, i18n } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('projects')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('active')
  const [createProjectOpen, setCreateProjectOpen] = useState(false)
  const [associateOpen, setAssociateOpen] = useState(false)

  const workspace = useQuery({
    queryKey: ['workspace', workspaceId],
    queryFn: () => apiRequest<Workspace>(`/workspaces/${workspaceId}`),
  })
  const projects = useQuery({
    queryKey: ['projects', workspaceId],
    queryFn: () =>
      apiRequest<{ items: Project[] }>(`/workspaces/${workspaceId}/projects`, {
        validate: isItemsEnvelope,
      }),
  })
  const perms = useQuery({
    queryKey: ['workspace-permissions', workspaceId],
    queryFn: () => apiRequest<{ permissions: string[] }>(`/workspaces/${workspaceId}/permissions`),
  })
  const safePermissions = Array.isArray(perms.data?.permissions) ? perms.data.permissions : []
  const canAssociate = safePermissions.includes('project:associate')
  const candidates = useQuery({
    queryKey: ['registry-project-candidates', workspaceId],
    queryFn: () =>
      apiRequest<{ items: { id: string; name: string }[] }>(
        `/workspaces/${workspaceId}/registry-project-candidates`,
        { validate: isItemsEnvelope },
      ),
    enabled: canAssociate,
  })

  if (workspace.isPending) {
    return (
      <div className="page-canvas page-canvas-wide">
        <LoadingPlates count={2} label={t('workspace.loading')} />
      </div>
    )
  }

  if (workspace.isError || !workspace.data) {
    return (
      <div className="page-canvas page-canvas-wide">
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void workspace.refetch()} />
      </div>
    )
  }

  const ws = workspace.data
  const canCreate = safePermissions.includes('project:create')
  const canManageMembers = safePermissions.includes('workspace:members')
  const projectItems = Array.isArray(projects.data?.items) ? projects.data.items : []
  const candidateItems = Array.isArray(candidates.data?.items) ? candidates.data.items : []
  const hasArchivedProjects = projectItems.some((p) => p.status === 'archived')
  const normalizedQuery = search.trim().toLowerCase()

  const filteredProjects = projectItems.filter((proj) => {
    if (statusFilter === 'active' && proj.status === 'archived') return false
    if (statusFilter === 'archived' && proj.status !== 'archived') return false
    if (!normalizedQuery) return true
    return (
      proj.name.toLowerCase().includes(normalizedQuery) ||
      (proj.description ?? '').toLowerCase().includes(normalizedQuery)
    )
  })

  const activeProjectsCount = projectItems.filter((p) => p.status !== 'archived').length
  const tabs: { id: WorkspaceTab; label: string; count?: string }[] = [
    {
      id: 'projects',
      label: t('workspace.tabProjects'),
      count: projects.isSuccess ? formatCount(activeProjectsCount, i18n.language) : undefined,
    },
  ]
  if (canManageMembers) {
    tabs.push({ id: 'members', label: t('workspace.tabMembers') })
  }
  tabs.push({ id: 'settings', label: t('workspace.tabSettings') })

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[
          { label: t('navigation.workspaces'), to: '/workspaces' },
          { label: <bdi>{ws.name}</bdi> },
        ]}
        mark={<WorkspaceMark seed={`${ws.id}:${ws.name}`} size={40} />}
        title={<bdi>{ws.name}</bdi>}
        meta={ws.status === 'archived' ? t('common.archived') : undefined}
        description={ws.description || t('workspace.projectContext')}
        actions={
          <>
            {canAssociate && (
              <Button type="button" variant="secondary" size="sm" onClick={() => setAssociateOpen(true)}>
                <Link2 size={14} aria-hidden="true" />
                <span>{t('workspace.associate')}</span>
              </Button>
            )}
            {canCreate && (
              <Button type="button" size="sm" onClick={() => setCreateProjectOpen(true)}>
                <Plus size={15} aria-hidden="true" />
                <span>{t('workspace.createProject')}</span>
              </Button>
            )}
          </>
        }
      />

      <SectionTabs
        items={tabs}
        activeId={activeTab}
        onChange={setActiveTab}
        ariaLabel={ws.name}
      />

      {activeTab === 'projects' && (
        <section className="tab-panel" aria-label={t('workspace.tabProjects')}>
          {(projectItems.length > 2 || hasArchivedProjects) && (
            <div className="toolbar-row">
              <div className="toolbar-search">
                <Search size={14} aria-hidden="true" />
                <input
                  type="search"
                  value={search}
                  onChange={(event) => setSearch(event.target.value)}
                  placeholder={t('workspace.searchProjects')}
                  aria-label={t('workspace.searchProjects')}
                />
              </div>
              {hasArchivedProjects && (
                <div className="segment-filter" role="group" aria-label={t('common.search')}>
                  {(['active', 'archived', 'all'] as StatusFilter[]).map((key) => (
                    <button
                      key={key}
                      type="button"
                      className={statusFilter === key ? 'segment-btn is-active' : 'segment-btn'}
                      onClick={() => setStatusFilter(key)}
                    >
                      {t(key === 'active' ? 'common.active' : key === 'archived' ? 'common.archived' : 'common.all')}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}

          {projects.isPending ? (
            <LoadingPlates count={2} label={t('workspace.projectsLoading')} />
          ) : projects.isError ? (
            <ErrorNotice message={t('workspace.projectsFailed')} onRetry={() => void projects.refetch()} />
          ) : projectItems.length === 0 ? (
            <EmptyPlate
              title={t('workspace.emptyProjects')}
              description={t('workspace.createProjectDesc')}
              glyph={<FolderGit2 size={34} strokeWidth={1.35} />}
              action={
                <div className="inline-actions">
                  {canCreate && (
                    <Button type="button" size="sm" onClick={() => setCreateProjectOpen(true)}>
                      <Plus size={14} aria-hidden="true" />
                      <span>{t('workspace.createProject')}</span>
                    </Button>
                  )}
                  {canAssociate && (
                    <Button type="button" variant="secondary" size="sm" onClick={() => setAssociateOpen(true)}>
                      <Link2 size={14} aria-hidden="true" />
                      <span>{t('workspace.associate')}</span>
                    </Button>
                  )}
                </div>
              }
            />
          ) : filteredProjects.length === 0 ? (
            <EmptyPlate
              title={t('workspace.noMatches')}
              action={
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    setSearch('')
                    setStatusFilter('all')
                  }}
                >
                  {t('common.clear')}
                </Button>
              }
            />
          ) : (
            <ul className={`gallery-grid ${filteredProjects.length === 1 ? 'is-single' : 'is-two'}`}>
              {filteredProjects.map((project) => (
                <li key={project.id}>
                  <Link
                    to={`/workspaces/${workspaceId}/projects/${project.id}`}
                    className={`home-plate project-plate ${filteredProjects.length === 1 ? 'is-featured' : ''}`}
                  >
                    <div className="home-plate-top">
                      <span className="project-plate-icon" aria-hidden="true">
                        <FolderGit2 size={18} strokeWidth={1.6} />
                      </span>
                      <span className="home-plate-arrow" aria-hidden="true">
                        <ArrowRight size={15} className="directional-icon" />
                      </span>
                    </div>
                    <div className="home-plate-copy">
                      <div className="plate-title-row">
                        <strong className="home-plate-title"><bdi>{project.name}</bdi></strong>
                        {project.status === 'archived' && (
                          <span className="subtle-state-tag">{t('common.archived')}</span>
                        )}
                      </div>
                      {project.description && (
                        <span className="home-plate-desc">{project.description}</span>
                      )}
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeTab === 'members' && canManageMembers && (
        <WorkspaceMembers workspaceId={workspaceId} />
      )}

      {activeTab === 'settings' && (
        <WorkspaceSettingsTab workspace={ws} canEdit={canCreate || canManageMembers} />
      )}

      {createProjectOpen && (
        <CreateEntityDialog
          title={t('workspace.createProject')}
          description={t('workspace.createProjectDesc')}
          nameLabel={t('workspace.projectName')}
          submitLabel={t('workspace.createProject')}
          endpoint={`/workspaces/${workspaceId}/projects`}
          maxLength={255}
          onClose={() => setCreateProjectOpen(false)}
          onCreated={async (created) => {
            setCreateProjectOpen(false)
            await queryClient.invalidateQueries({ queryKey: ['projects', workspaceId] })
            navigate(`/workspaces/${workspaceId}/projects/${created.id}`)
          }}
        />
      )}

      {associateOpen && (
        <AssociateProjectDialog
          workspaceId={workspaceId}
          candidates={candidateItems}
          onClose={() => setAssociateOpen(false)}
        />
      )}
    </div>
  )
}

function CreateEntityDialog({
  title,
  description,
  nameLabel,
  submitLabel,
  endpoint,
  maxLength,
  onClose,
  onCreated,
}: {
  title: string
  description: string
  nameLabel: string
  submitLabel: string
  endpoint: string
  maxLength: number
  onClose: () => void
  onCreated: (created: { id: string }) => Promise<void>
}) {
  const { t } = useTranslation()
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [name, setName] = useState('')
  const [desc, setDesc] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0)
    return () => window.clearTimeout(timer)
  }, [])

  const mutation = useMutation({
    mutationFn: () =>
      apiRequest<{ id: string }>(endpoint, {
        method: 'POST',
        body: JSON.stringify({ name: name.trim(), description: desc.trim() }),
      }),
    onSuccess: async (created) => {
      await onCreated(created)
    },
    onError: (cause) => {
      setError(cause instanceof Error ? cause.message : t('common.requestFailed'))
    },
  })

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault()
    if (!name.trim() || mutation.isPending) return
    setError('')
    mutation.mutate()
  }

  return (
    <Dialog open title={title} description={description} busy={mutation.isPending} onClose={onClose}>
      <form className="home-create-form" onSubmit={handleSubmit}>
        <label className="home-field">
          <span>{nameLabel}</span>
          <input
            ref={inputRef}
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
            maxLength={maxLength}
            autoComplete="off"
          />
        </label>
        <label className="home-field">
          <span>{t('home.optionalDescription')}</span>
          <textarea
            value={desc}
            onChange={(event) => setDesc(event.target.value)}
            maxLength={4000}
            rows={2}
          />
        </label>
        {error && <p role="alert" className="home-form-error">{error}</p>}
        <div className="confirm-actions">
          <Button type="button" variant="ghost" disabled={mutation.isPending} onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" disabled={mutation.isPending || !name.trim()}>
            {mutation.isPending ? t('home.creating') : submitLabel}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function AssociateProjectDialog({
  workspaceId,
  candidates,
  onClose,
}: {
  workspaceId: string
  candidates: { id: string; name: string }[]
  onClose: () => void
}) {
  const { t } = useTranslation()
  const queryClient = useQueryClient()
  const [projectId, setProjectId] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')

  const associate = useMutation({
    mutationFn: () => {
      const selected = candidates.find((item) => item.id === projectId)
      const resolvedName = displayName.trim() || selected?.name || ''
      return apiRequest(`/workspaces/${workspaceId}/projects/associate`, {
        method: 'POST',
        body: JSON.stringify({ registry_project_id: projectId, name: resolvedName }),
      })
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['projects', workspaceId] })
      onClose()
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : t('common.requestFailed')),
  })

  return (
    <Dialog
      open
      title={t('workspace.associateTitle')}
      description={t('workspace.associateDesc')}
      busy={associate.isPending}
      onClose={onClose}
    >
      <form
        className="home-create-form"
        onSubmit={(event) => {
          event.preventDefault()
          if (!projectId || associate.isPending) return
          setError('')
          associate.mutate()
        }}
      >
        <label className="home-field">
          <span>{t('workspace.registryProject')}</span>
          <select
            value={projectId}
            onChange={(event) => {
              const id = event.target.value
              setProjectId(id)
              const match = candidates.find((item) => item.id === id)
              if (match && !displayName.trim()) setDisplayName(match.name)
            }}
            required
          >
            <option value="">{t('workspace.chooseProject')}</option>
            {candidates.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name} · {item.id}
              </option>
            ))}
          </select>
        </label>
        <label className="home-field">
          <span>{t('workspace.associateName')}</span>
          <input
            value={displayName}
            onChange={(event) => setDisplayName(event.target.value)}
            maxLength={255}
            required
          />
        </label>
        {error && <p role="alert" className="home-form-error">{error}</p>}
        <div className="confirm-actions">
          <Button type="button" variant="ghost" disabled={associate.isPending} onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button type="submit" disabled={associate.isPending || !projectId}>
            {t('workspace.associate')}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

function WorkspaceMembers({ workspaceId }: { workspaceId: string }) {
  const { t } = useTranslation()
  const roleLabel = useRoleLabel()
  const queryClient = useQueryClient()
  const [userId, setUserId] = useState('')
  const [role, setRole] = useState('viewer')
  const [error, setError] = useState('')
  const [removeTarget, setRemoveTarget] = useState<Member | null>(null)
  const [removing, setRemoving] = useState(false)

  const members = useQuery({
    queryKey: ['workspace-members', workspaceId],
    queryFn: () =>
      apiRequest<{ items: Member[] }>(`/workspaces/${workspaceId}/members`, {
        validate: isItemsEnvelope,
      }),
  })
  const candidates = useQuery({
    queryKey: ['member-candidates'],
    queryFn: () =>
      apiRequest<{ items: Candidate[] }>('/members/candidates', {
        validate: isItemsEnvelope,
      }),
  })
  const update = useMutation({
    mutationFn: () =>
      apiRequest(`/workspaces/${workspaceId}/members`, {
        method: 'PUT',
        body: JSON.stringify({ user_id: userId, role }),
      }),
    onSuccess: async () => {
      setUserId('')
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['workspace-members', workspaceId] })
    },
    onError: (cause) => setError(cause instanceof Error ? cause.message : t('common.requestFailed')),
  })

  async function confirmRemoveMember() {
    if (!removeTarget || removing) return
    setRemoving(true)
    setError('')
    try {
      await apiRequest(`/workspaces/${workspaceId}/members/${removeTarget.id}`, {
        method: 'DELETE',
        allowEmpty: true,
      })
      setRemoveTarget(null)
      await queryClient.invalidateQueries({ queryKey: ['workspace-members', workspaceId] })
    } catch (cause) {
      setRemoveTarget(null)
      setError(cause instanceof Error ? cause.message : t('common.requestFailed'))
    } finally {
      setRemoving(false)
    }
  }

  const memberItems = Array.isArray(members.data?.items) ? members.data.items : []
  const candidateItems = Array.isArray(candidates.data?.items) ? candidates.data.items : []

  return (
    <section className="tab-panel settings-layout" aria-label={t('workspace.members')}>
      <form
        className="inline-add-bar"
        onSubmit={(event) => {
          event.preventDefault()
          if (!userId || update.isPending) return
          update.mutate()
        }}
      >
        <label className="inline-add-field">
          <span>{t('workspace.user')}</span>
          <select value={userId} onChange={(e) => setUserId(e.target.value)} required>
            <option value="">{t('workspace.chooseUser')}</option>
            {candidateItems.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                {candidate.display_name}{candidate.email ? ` · ${candidate.email}` : ''}
              </option>
            ))}
          </select>
        </label>
        <label className="inline-add-field inline-add-role">
          <span>{t('workspace.role')}</span>
          <select value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="viewer">{t('workspace.viewer')}</option>
            <option value="workspace_admin">{t('workspace.admin')}</option>
          </select>
        </label>
        <Button type="submit" variant="secondary" size="sm" disabled={update.isPending || !userId}>
          <UserPlus size={14} aria-hidden="true" />
          <span>{t('workspace.addMember')}</span>
        </Button>
      </form>

      {error && <p role="alert" className="home-form-error">{error}</p>}

      {memberItems.length === 0 ? (
        <EmptyPlate title={t('workspace.emptyMembers')} />
      ) : (
        <ul className="member-clean-list">
          {memberItems.map((member) => (
            <li key={`${member.id}-${member.role}`} className="member-clean-row">
              <div className="member-clean-identity">
                <span className="member-initial" aria-hidden="true">
                  {member.display_name.slice(0, 1).toUpperCase()}
                </span>
                <div>
                  <strong><bdi>{member.display_name}</bdi></strong>
                  {member.email && <span className="member-email"><bdi dir="ltr">{member.email}</bdi></span>}
                </div>
              </div>
              <div className="member-clean-actions">
                <span className="subtle-state-tag">{roleLabel(member.role)}</span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={removing}
                  onClick={() => setRemoveTarget(member)}
                >
                  <Trash2 size={14} aria-hidden="true" />
                  <span>{t('workspace.remove')}</span>
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <ConfirmDialog
        open={removeTarget !== null}
        title={t('workspace.removeMemberTitle')}
        description={removeTarget ? t('workspace.removeMemberDesc', { name: removeTarget.display_name }) : ''}
        confirmLabel={t('workspace.remove')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={removing}
        onCancel={() => setRemoveTarget(null)}
        onConfirm={() => void confirmRemoveMember()}
      />
    </section>
  )
}

function WorkspaceSettingsTab({ workspace, canEdit }: { workspace: Workspace; canEdit: boolean }) {
  const { t } = useTranslation()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [name, setName] = useState(workspace.name)
  const [description, setDescription] = useState(workspace.description ?? '')
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [confirmArchive, setConfirmArchive] = useState(false)
  const [archiving, setArchiving] = useState(false)

  const dirty =
    name.trim() !== workspace.name || (description.trim() || '') !== (workspace.description ?? '')

  const saveMutation = useMutation({
    mutationFn: () =>
      apiRequest<Workspace>(`/workspaces/${workspace.id}`, {
        method: 'PATCH',
        body: JSON.stringify({
          name: name.trim(),
          description: description.trim(),
        }),
      }),
    onSuccess: async (updated) => {
      queryClient.setQueryData(['workspace', workspace.id], updated)
      await queryClient.invalidateQueries({ queryKey: ['workspaces'] })
      setFeedback(t('workspace.workspaceSaved'))
      setError('')
    },
    onError: (cause) => {
      setFeedback('')
      setError(cause instanceof Error ? cause.message : t('common.requestFailed'))
    },
  })

  const archiveWorkspace = async () => {
    if (archiving) return
    setArchiving(true)
    try {
      await apiRequest(`/workspaces/${workspace.id}/archive`, {
        method: 'POST',
        allowEmpty: true,
      })
      setConfirmArchive(false)
      await queryClient.invalidateQueries({ queryKey: ['workspaces'] })
      navigate('/workspaces', { replace: true })
    } catch (cause) {
      setConfirmArchive(false)
      setError(cause instanceof Error ? cause.message : t('common.requestFailed'))
    } finally {
      setArchiving(false)
    }
  }

  return (
    <section className="tab-panel settings-layout" aria-label={t('workspace.workspaceSettings')}>
      <form
        className="settings-section"
        onSubmit={(event) => {
          event.preventDefault()
          if (!canEdit || !dirty || !name.trim() || saveMutation.isPending) return
          setFeedback('')
          setError('')
          saveMutation.mutate()
        }}
      >
        <div className="settings-section-head">
          <h2>{t('workspace.workspaceSettings')}</h2>
          <CopyIdButton value={workspace.id} />
        </div>
        {!canEdit && <p className="settings-note">{t('workspace.noWorkspacePermission')}</p>}
        <label className="home-field">
          <span>{t('workspace.workspaceName')}</span>
          <input
            value={name}
            onChange={(event) => setName(event.target.value)}
            disabled={!canEdit}
            required
            maxLength={160}
          />
        </label>
        <label className="home-field">
          <span>{t('common.description')}</span>
          <textarea
            value={description}
            onChange={(event) => setDescription(event.target.value)}
            disabled={!canEdit}
            maxLength={4000}
            rows={3}
          />
        </label>
        {feedback && <p role="status" className="settings-success">{feedback}</p>}
        {error && <p role="alert" className="home-form-error">{error}</p>}
        {canEdit && (
          <div className="form-actions">
            <Button type="submit" disabled={!dirty || !name.trim() || saveMutation.isPending}>
              {t('common.save')}
            </Button>
          </div>
        )}
      </form>

      {canEdit && workspace.status !== 'archived' && (
        <div className="settings-section danger-zone">
          <div>
            <h2>{t('workspace.dangerZone')}</h2>
            <p className="settings-note">{t('workspace.dangerZoneCopy')}</p>
          </div>
          <div>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={archiving}
              onClick={() => setConfirmArchive(true)}
            >
              {t('workspace.archiveWorkspace')}
            </Button>
          </div>
        </div>
      )}

      <ConfirmDialog
        open={confirmArchive}
        title={t('workspace.archiveWorkspaceTitle')}
        description={t('workspace.archiveWorkspaceDesc')}
        confirmLabel={t('workspace.archiveWorkspace')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={archiving}
        onCancel={() => setConfirmArchive(false)}
        onConfirm={() => void archiveWorkspace()}
      />
    </section>
  )
}

/* ==========================================================================
   Project View (/workspaces/:workspaceId/projects/:projectId)
   ========================================================================== */

export function ProjectPage() {
  const { workspaceId = '', projectId = '' } = useParams()
  return <ProjectDetailView key={`${workspaceId}:${projectId}`} workspaceId={workspaceId} projectId={projectId} />
}

function ProjectDetailView({ workspaceId, projectId }: { workspaceId: string; projectId: string }) {
  const { t } = useTranslation()
  const roleLabel = useRoleLabel()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState<ProjectTab>('overview')
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState('')
  const [confirmArchive, setConfirmArchive] = useState(false)
  const [archiving, setArchiving] = useState(false)
  const [removeTarget, setRemoveTarget] = useState<Member | null>(null)
  const [removing, setRemoving] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [userId, setUserId] = useState('')

  const workspace = useQuery({
    queryKey: ['workspace', workspaceId],
    queryFn: () => apiRequest<Workspace>(`/workspaces/${workspaceId}`),
    enabled: Boolean(workspaceId),
  })
  const project = useQuery({
    queryKey: ['project', workspaceId, projectId],
    queryFn: () => apiRequest<Project>(`/workspaces/${workspaceId}/projects/${projectId}`),
  })
  const members = useQuery({
    queryKey: ['project-members', workspaceId, projectId],
    queryFn: () =>
      apiRequest<{ items: Member[] }>(`/workspaces/${workspaceId}/projects/${projectId}/members`, {
        validate: isItemsEnvelope,
      }),
    enabled: project.data?.status === 'active',
  })
  const candidates = useQuery({
    queryKey: ['member-candidates'],
    queryFn: () =>
      apiRequest<{ items: Candidate[] }>('/members/candidates', {
        validate: isItemsEnvelope,
      }),
  })
  const perms = useQuery({
    queryKey: ['project-permissions', workspaceId, projectId],
    queryFn: () => apiRequest<{ permissions: string[] }>(`/workspaces/${workspaceId}/projects/${projectId}/permissions`),
  })

  if (project.isPending) {
    return (
      <div className="page-canvas page-canvas-wide">
        <LoadingPlates count={3} label={t('workspace.loadingProject')} className="gallery-grid-3" />
      </div>
    )
  }
  if (project.isError || !project.data) {
    return (
      <div className="page-canvas page-canvas-wide">
        <ErrorNotice message={t('common.unavailable')} onRetry={() => void project.refetch()} />
      </div>
    )
  }

  const current = project.data
  const permissions = Array.isArray(perms.data?.permissions) ? perms.data.permissions : []
  const canUpdate = permissions.includes('project:update')
  const canArchive = permissions.includes('project:archive')
  const canManageMembers = permissions.includes('project:members')
  const memberItems = Array.isArray(members.data?.items) ? members.data.items : []
  const candidateItems = Array.isArray(candidates.data?.items) ? candidates.data.items : []
  const base = `/workspaces/${workspaceId}/projects/${projectId}`

  const save = async (event: FormEvent) => {
    event.preventDefault()
    try {
      const result = await apiRequest<Project>(base, {
        method: 'PATCH',
        body: JSON.stringify({
          name: name.trim() || current.name,
          description: description.trim() || current.description,
        }),
      })
      queryClient.setQueryData(['project', workspaceId, projectId], result)
      await queryClient.invalidateQueries({ queryKey: ['projects', workspaceId] })
      setName('')
      setDescription('')
      setFeedback(t('workspace.projectSaved'))
      setError('')
    } catch (cause) {
      setFeedback('')
      setError((cause as Error).message)
    }
  }

  const archive = async () => {
    if (archiving) return
    setArchiving(true)
    try {
      await apiRequest(`${base}/archive`, { method: 'POST', allowEmpty: true })
      setConfirmArchive(false)
      await queryClient.invalidateQueries({ queryKey: ['projects', workspaceId] })
      navigate(`/workspaces/${workspaceId}`, { replace: true })
    } catch (cause) {
      setConfirmArchive(false)
      setError((cause as Error).message)
    } finally {
      setArchiving(false)
    }
  }

  const addMember = async (event: FormEvent) => {
    event.preventDefault()
    if (!userId) return
    try {
      await apiRequest(`${base}/members`, {
        method: 'PUT',
        body: JSON.stringify({ user_id: userId, role: 'project_member' }),
      })
      setUserId('')
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['project-members', workspaceId, projectId] })
    } catch (cause) {
      setError((cause as Error).message)
    }
  }

  const confirmRemoveMember = async () => {
    if (!removeTarget || removing) return
    setRemoving(true)
    try {
      await apiRequest(`${base}/members/${removeTarget.id}`, {
        method: 'DELETE',
        allowEmpty: true,
      })
      setRemoveTarget(null)
      setError('')
      await queryClient.invalidateQueries({ queryKey: ['project-members', workspaceId, projectId] })
    } catch (cause) {
      setRemoveTarget(null)
      setError((cause as Error).message)
    } finally {
      setRemoving(false)
    }
  }

  const lifecycleGroups = [
    {
      title: t('navigation.dataDiscovery'),
      items: [
        { to: `${base}/catalog`, title: t('catalog.title'), desc: t('catalog.summary'), icon: Database },
        { to: `${base}/acquisitions`, title: t('navigation.acquisition'), desc: t('catalog.addData'), icon: Download },
      ],
    },
    {
      title: t('navigation.engineering'),
      items: [
        { to: `${base}/pipelines`, title: t('navigation.processing'), desc: t('pipelines.title'), icon: Workflow },
        { to: `${base}/quality`, title: t('quality.title'), desc: t('quality.intro'), icon: ShieldCheck },
        { to: `${base}/storage`, title: t('workspace.storage'), desc: t('storage.intro'), icon: HardDrive },
      ],
    },
    {
      title: t('navigation.delivery'),
      items: [
        { to: `${base}/products`, title: t('products.title'), desc: t('products.intro'), icon: Package },
        { to: `${base}/operations`, title: t('operations.title'), desc: t('operations.intro'), icon: ListChecks },
      ],
    },
  ]

  return (
    <div className="page-canvas page-canvas-wide">
      <PageHeader
        breadcrumbs={[
          { label: t('navigation.workspaces'), to: '/workspaces' },
          { label: <bdi>{workspace.data?.name ?? t('common.workspace')}</bdi>, to: `/workspaces/${workspaceId}` },
          { label: <bdi>{current.name}</bdi> },
        ]}
        eyebrow={current.status === 'active' ? t('common.active') : current.status}
        title={<bdi>{current.name}</bdi>}
        description={current.description || t('workspace.openToolsHint')}
        actions={<CopyIdButton value={current.id} />}
      />

      <SectionTabs
        items={[
          { id: 'overview', label: t('workspace.tabOverview') },
          { id: 'members', label: t('workspace.tabMembers') },
          { id: 'settings', label: t('workspace.tabSettings') },
        ]}
        activeId={activeTab}
        onChange={setActiveTab}
        ariaLabel={current.name}
      />

      {activeTab === 'overview' && (
        <div className="tab-panel lifecycle-groups">
          {lifecycleGroups.map((group) => (
            <section key={group.title} className="lifecycle-group">
              <h2 className="lifecycle-group-title">{group.title}</h2>
              <ul className="lifecycle-grid">
                {group.items.map(({ to, title, desc, icon: Icon }) => (
                  <li key={to}>
                    <Link to={to} className="home-plate lifecycle-tile">
                      <div className="home-plate-top">
                        <span className="project-plate-icon" aria-hidden="true">
                          <Icon size={17} strokeWidth={1.6} />
                        </span>
                        <span className="home-plate-arrow" aria-hidden="true">
                          <ArrowRight size={14} className="directional-icon" />
                        </span>
                      </div>
                      <div className="home-plate-copy">
                        <strong className="lifecycle-tile-title">{title}</strong>
                        <span className="home-plate-desc">{desc}</span>
                      </div>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      )}

      {activeTab === 'members' && (
        <section className="tab-panel settings-layout" aria-label={t('workspace.projectMembers')}>
          {current.status === 'active' && canManageMembers && (
            <form className="inline-add-bar" onSubmit={(event) => void addMember(event)}>
              <label className="inline-add-field">
                <span>{t('workspace.user')}</span>
                <select value={userId} onChange={(e) => setUserId(e.target.value)} required>
                  <option value="">{t('workspace.chooseUser')}</option>
                  {candidateItems.map((candidate) => (
                    <option key={candidate.id} value={candidate.id}>
                      {candidate.display_name}{candidate.email ? ` · ${candidate.email}` : ''}
                    </option>
                  ))}
                </select>
              </label>
              <Button type="submit" variant="secondary" size="sm" disabled={!userId}>
                <UserPlus size={14} aria-hidden="true" />
                <span>{t('workspace.addProjectMember')}</span>
              </Button>
            </form>
          )}
          {error && <p role="alert" className="home-form-error">{error}</p>}
          {memberItems.length === 0 ? (
            <EmptyPlate title={t('workspace.emptyMembers')} />
          ) : (
            <ul className="member-clean-list">
              {memberItems.map((member) => (
                <li key={`${member.id}-${member.role}`} className="member-clean-row">
                  <div className="member-clean-identity">
                    <span className="member-initial" aria-hidden="true">
                      {member.display_name.slice(0, 1).toUpperCase()}
                    </span>
                    <div>
                      <strong><bdi>{member.display_name}</bdi></strong>
                      {member.email && <span className="member-email"><bdi dir="ltr">{member.email}</bdi></span>}
                    </div>
                  </div>
                  <div className="member-clean-actions">
                    <span className="subtle-state-tag">{roleLabel(member.role)}</span>
                    {canManageMembers && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={removing}
                        onClick={() => setRemoveTarget(member)}
                      >
                        <Trash2 size={14} aria-hidden="true" />
                        <span>{t('workspace.remove')}</span>
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {activeTab === 'settings' && (
        <section className="tab-panel settings-layout" aria-label={t('workspace.settings')}>
          <form onSubmit={(event) => void save(event)} className="settings-section">
            <div className="settings-section-head">
              <h2>{t('workspace.settings')}</h2>
              <span className="subtle-state-tag"><bdi dir="ltr">{current.id}</bdi></span>
            </div>
            {!canUpdate && <p className="settings-note">{t('workspace.noProjectPermission')}</p>}
            <label className="home-field">
              <span>{t('common.name')}</span>
              <input
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={current.name}
                disabled={!canUpdate}
              />
            </label>
            <label className="home-field">
              <span>{t('common.description')}</span>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={current.description || ''}
                disabled={!canUpdate}
                rows={3}
              />
            </label>
            {feedback && <p role="status" className="settings-success">{feedback}</p>}
            {error && <p role="alert" className="home-form-error">{error}</p>}
            {canUpdate && (
              <div className="form-actions">
                <Button type="submit">{t('common.save')}</Button>
              </div>
            )}
          </form>

          {current.status === 'active' && canArchive && (
            <div className="settings-section danger-zone">
              <div>
                <h2>{t('workspace.dangerZone')}</h2>
                <p className="settings-note">{t('workspace.projectDangerCopy')}</p>
              </div>
              <div>
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={archiving}
                  onClick={() => setConfirmArchive(true)}
                >
                  {t('workspace.archive')}
                </Button>
              </div>
            </div>
          )}
        </section>
      )}

      <ConfirmDialog
        open={confirmArchive}
        title={t('workspace.archiveConfirmTitle')}
        description={t('workspace.archiveConfirmDesc')}
        confirmLabel={t('workspace.archive')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={archiving}
        onCancel={() => setConfirmArchive(false)}
        onConfirm={() => void archive()}
      />
      <ConfirmDialog
        open={removeTarget !== null}
        title={t('workspace.removeMemberTitle')}
        description={removeTarget ? t('workspace.removeMemberDesc', { name: removeTarget.display_name }) : ''}
        confirmLabel={t('workspace.remove')}
        cancelLabel={t('common.cancel')}
        destructive
        pending={removing}
        onCancel={() => setRemoveTarget(null)}
        onConfirm={() => void confirmRemoveMember()}
      />
    </div>
  )
}
