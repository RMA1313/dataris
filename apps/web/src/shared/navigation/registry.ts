import type { LucideIcon } from 'lucide-react'
import {
  Activity,
  Bookmark,
  Building2,
  CalendarDays,
  CheckSquare,
  Compass,
  Database,
  Download,
  FolderKanban,
  HardDrive,
  Home,
  Inbox,
  Layers3,
  Package,
  Shield,
  ShieldCheck,
  Workflow,
} from 'lucide-react'

export type NavAudience = 'internal' | 'external'
export type NavRuntimeMode = 'connected' | 'preview'
export type NavAvailability =
  | 'available'
  | 'preview_only'
  | 'requires_context'
  | 'not_implemented'
  | 'unavailable'
  | 'forbidden'

export type ExperienceProfileId = 'E01' | 'E02' | 'E03' | 'E04' | 'E05' | 'E06' | 'E07'

export type LayoutFamily =
  | 'editorial'
  | 'dense'
  | 'detail'
  | 'board'
  | 'timeline'
  | 'workspace-full'
  | 'spatial'
  | 'canvas'
  | 'focused-form'
  | 'customer'

export type NavSectionId = 'personal' | 'workspace' | 'project' | 'admin' | 'customer'

export interface NavDestination {
  id: string
  labelKey: string
  section: NavSectionId
  parentId?: string
  to?: string
  icon: LucideIcon
  allowedAudiences: NavAudience[]
  requiredPermissions?: string[]
  requiredContext?: 'none' | 'workspace' | 'project'
  supportedModes: NavRuntimeMode[]
  availability: NavAvailability
  searchAliases: string[]
  matchPatterns: string[]
  shortcut?: string
  layoutFamily: LayoutFamily
  /** Lower number = higher priority inside each Experience Profile */
  profileOrder?: Partial<Record<ExperienceProfileId, number>>
  /** Show in sidebar for these profiles (omit = all allowed internal profiles) */
  profiles?: ExperienceProfileId[]
  end?: boolean
}

export interface ExperienceProfileMeta {
  id: ExperienceProfileId
  labelKey: string
  shortKey: string
}

export const EXPERIENCE_PROFILES: ExperienceProfileMeta[] = [
  { id: 'E01', labelKey: 'experience.E01', shortKey: 'experience.short.E01' },
  { id: 'E02', labelKey: 'experience.E02', shortKey: 'experience.short.E02' },
  { id: 'E03', labelKey: 'experience.E03', shortKey: 'experience.short.E03' },
  { id: 'E04', labelKey: 'experience.E04', shortKey: 'experience.short.E04' },
  { id: 'E05', labelKey: 'experience.E05', shortKey: 'experience.short.E05' },
  { id: 'E06', labelKey: 'experience.E06', shortKey: 'experience.short.E06' },
  { id: 'E07', labelKey: 'experience.E07', shortKey: 'experience.short.E07' },
]

/**
 * Single declarative source of truth for navigation destinations, Command Palette,
 * breadcrumbs, active route matching, and role-aware sidebar ordering.
 */
export const NAV_DESTINATIONS: NavDestination[] = [
  // Personal
  {
    id: 'home',
    labelKey: 'navigation.home',
    section: 'personal',
    to: '/overview',
    icon: Home,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'available',
    searchAliases: ['home', 'overview', 'dashboard', 'خانه', 'نمای کلی', 'شروع'],
    matchPatterns: ['/', '/overview'],
    shortcut: 'G H',
    layoutFamily: 'editorial',
    end: true,
    profileOrder: { E01: 1, E02: 1, E03: 1, E04: 2, E05: 2, E06: 1 },
  },
  {
    id: 'my-work',
    labelKey: 'navigation.myWork',
    section: 'personal',
    to: '/my-work',
    icon: CheckSquare,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['my work', 'tasks', 'daily', 'کارتابل من', 'فعالیت های من', 'روزانه'],
    matchPatterns: ['/my-work'],
    shortcut: 'G M',
    layoutFamily: 'dense',
    profileOrder: { E01: 2, E02: 2, E03: 2, E04: 1, E05: 1, E06: 2 },
  },
  {
    id: 'inbox',
    labelKey: 'navigation.inbox',
    section: 'personal',
    to: '/inbox',
    icon: Inbox,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['inbox', 'decisions', 'approvals', 'کارتابل', 'پیام ها', 'تصمیم ها'],
    matchPatterns: ['/inbox', '/decisions'],
    shortcut: 'G I',
    layoutFamily: 'dense',
    profileOrder: { E01: 3, E02: 3, E03: 3, E04: 3, E05: 3, E06: 3 },
  },
  {
    id: 'calendar',
    labelKey: 'navigation.calendar',
    section: 'personal',
    to: '/calendar',
    icon: CalendarDays,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['calendar', 'schedule', 'jalali', 'تقویم', 'سررسیدها'],
    matchPatterns: ['/calendar'],
    shortcut: 'G C',
    layoutFamily: 'timeline',
    profileOrder: { E01: 4, E02: 4, E03: 4, E04: 4, E05: 4, E06: 4 },
  },
  {
    id: 'bookmarks',
    labelKey: 'navigation.bookmarks',
    section: 'personal',
    to: '/bookmarks',
    icon: Bookmark,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['bookmarks', 'saved', 'recent', 'نشان ها', 'نشان‌شده‌ها', 'اخیر'],
    matchPatterns: ['/bookmarks'],
    shortcut: 'G B',
    layoutFamily: 'editorial',
    profileOrder: { E01: 5, E02: 5, E03: 5, E04: 5, E05: 5, E06: 5 },
  },
  // Global domains (independent of forced workspace/project selection!)
  {
    id: 'workspaces',
    labelKey: 'navigation.workspaces',
    section: 'workspace',
    to: '/workspaces',
    icon: FolderKanban,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'available',
    searchAliases: ['workspaces', 'spaces', 'فضاهای کاری', 'فضای کاری'],
    matchPatterns: ['/workspaces', '/workspaces/:workspaceId'],
    shortcut: 'G W',
    layoutFamily: 'editorial',
    end: true,
    profileOrder: { E01: 1, E02: 4, E03: 4, E04: 5, E05: 6, E06: 4 },
  },
  {
    id: 'projects',
    labelKey: 'navigation.projects',
    section: 'workspace',
    to: '/projects',
    icon: Layers3,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'available',
    searchAliases: ['projects', 'پروژه ها', 'پروژه‌ها', 'همه پروژه ها'],
    matchPatterns: ['/projects'],
    shortcut: 'G P',
    layoutFamily: 'dense',
    profileOrder: { E01: 2, E02: 3, E03: 1, E04: 2, E05: 4, E06: 5 },
  },
  {
    id: 'catalog-global',
    labelKey: 'navigation.dataAssets',
    section: 'workspace',
    to: '/catalog',
    icon: Database,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'available',
    searchAliases: ['catalog', 'assets', 'data assets', 'دارایی های داده', 'دارایی‌های داده', 'کاتالوگ', 'داده ها'],
    matchPatterns: ['/catalog'],
    shortcut: 'G D',
    layoutFamily: 'dense',
    profileOrder: { E01: 3, E02: 1, E03: 3, E04: 3, E05: 2, E06: 6 },
  },
  {
    id: 'sources-global',
    labelKey: 'navigation.sourceAtlas',
    section: 'workspace',
    to: '/sources',
    icon: Compass,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['sources', 'atlas', 'publishers', 'اطلس منابع', 'منابع', 'منابع داده'],
    matchPatterns: ['/sources', '/sources/*'],
    shortcut: 'G S',
    layoutFamily: 'dense',
    profileOrder: { E01: 4, E02: 2, E03: 5, E04: 4, E05: 5, E06: 7 },
  },
  {
    id: 'publishers',
    labelKey: 'navigation.publishers',
    section: 'workspace',
    parentId: 'sources-global',
    to: '/publishers',
    icon: Building2,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'preview_only',
    searchAliases: ['publishers', 'platforms', 'organizations', 'ناشران', 'بسترهای انتشار', 'سازمان‌ها'],
    matchPatterns: ['/publishers'],
    layoutFamily: 'editorial',
    profileOrder: { E01: 5, E02: 5, E03: 6, E04: 6, E05: 7, E06: 8 },
  },
  // Project-context lifecycle items
  {
    id: 'project-overview',
    labelKey: 'navigation.projectOverview',
    section: 'project',
    parentId: 'projects',
    icon: FolderKanban,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['project overview', 'نمای کلی پروژه'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId'],
    layoutFamily: 'detail',
    end: true,
    profileOrder: { E01: 1, E02: 1, E03: 1, E04: 1, E05: 2, E06: 3 },
  },
  {
    id: 'project-catalog',
    labelKey: 'navigation.catalog',
    section: 'project',
    parentId: 'project-overview',
    icon: Database,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['project catalog', 'datasets', 'assets', 'کاتالوگ پروژه', 'داده های پروژه'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId/catalog*'],
    layoutFamily: 'dense',
    profileOrder: { E01: 2, E02: 2, E03: 2, E04: 2, E05: 3, E06: 4 },
  },
  {
    id: 'project-acquisition',
    labelKey: 'navigation.acquisition',
    section: 'project',
    parentId: 'project-overview',
    icon: Download,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['acquisition', 'upload', 'crawl', 'گردآوری', 'بارگذاری'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId/acquisitions*'],
    layoutFamily: 'focused-form',
    profileOrder: { E01: 5, E02: 3, E03: 4, E04: 3, E05: 5, E06: 5 },
  },
  {
    id: 'project-processing',
    labelKey: 'navigation.processing',
    section: 'project',
    parentId: 'project-overview',
    icon: Workflow,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['processing', 'pipelines', 'silver', 'gold', 'schedules', 'پردازش', 'جریان داده', 'زمان بندی'],
    matchPatterns: [
      '/workspaces/:workspaceId/projects/:projectId/pipelines*',
      '/workspaces/:workspaceId/projects/:projectId/transformations*',
      '/workspaces/:workspaceId/projects/:projectId/gold-studio*',
      '/workspaces/:workspaceId/projects/:projectId/schedules*',
    ],
    layoutFamily: 'workspace-full',
    profileOrder: { E01: 6, E02: 4, E03: 3, E04: 4, E05: 6, E06: 6 },
  },
  {
    id: 'project-quality',
    labelKey: 'navigation.quality',
    section: 'project',
    parentId: 'project-overview',
    icon: ShieldCheck,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['quality', 'acceptance', 'rules', 'کیفیت', 'کنترل کیفیت', 'پذیرش'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId/quality*'],
    layoutFamily: 'dense',
    profileOrder: { E01: 3, E02: 5, E03: 5, E04: 5, E05: 1, E06: 7 },
  },
  {
    id: 'project-products',
    labelKey: 'navigation.products',
    section: 'project',
    parentId: 'project-overview',
    icon: Package,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['products', 'packages', 'publications', 'محصولات', 'انتشار', 'تحویل'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId/products*'],
    layoutFamily: 'detail',
    profileOrder: { E01: 4, E02: 6, E03: 3, E04: 6, E05: 4, E06: 8 },
  },
  {
    id: 'project-operations',
    labelKey: 'navigation.operations',
    section: 'project',
    parentId: 'project-overview',
    icon: Activity,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['operations', 'runs', 'crawls', 'عملیات', 'اجراها'],
    matchPatterns: [
      '/workspaces/:workspaceId/projects/:projectId/operations*',
      '/workspaces/:workspaceId/projects/:projectId/crawls*',
    ],
    layoutFamily: 'dense',
    profileOrder: { E01: 7, E02: 7, E03: 6, E04: 7, E05: 7, E06: 1 },
  },
  {
    id: 'project-storage',
    labelKey: 'navigation.storage',
    section: 'project',
    parentId: 'project-overview',
    icon: HardDrive,
    allowedAudiences: ['internal'],
    requiredContext: 'project',
    supportedModes: ['connected', 'preview'],
    availability: 'requires_context',
    searchAliases: ['storage', 'quota', 'ذخیره سازی', 'سهمیه'],
    matchPatterns: ['/workspaces/:workspaceId/projects/:projectId/storage*'],
    layoutFamily: 'detail',
    profileOrder: { E01: 8, E02: 8, E03: 7, E04: 8, E05: 8, E06: 2 },
  },
  // Administration
  {
    id: 'admin',
    labelKey: 'navigation.administration',
    section: 'admin',
    to: '/admin',
    icon: Shield,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'available',
    searchAliases: ['admin', 'administration', 'settings', 'system', 'مدیریت', 'مدیریت سامانه', 'تنظیمات'],
    matchPatterns: ['/admin'],
    shortcut: 'G A',
    layoutFamily: 'detail',
    profileOrder: { E01: 1, E02: 1, E03: 1, E04: 1, E05: 1, E06: 1 },
  },
  // Future roadmap destinations registered centrally but NOT rendered in sidebar until implemented
  {
    id: 'future-business',
    labelKey: 'navigation.business',
    section: 'workspace',
    icon: FolderKanban,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'not_implemented',
    searchAliases: ['business', 'customers', 'requests', 'کسب و کار', 'کارفرمایان', 'درخواست ها'],
    matchPatterns: [],
    layoutFamily: 'dense',
  },
  {
    id: 'future-planning',
    labelKey: 'navigation.dataPlanning',
    section: 'workspace',
    icon: FolderKanban,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'not_implemented',
    searchAliases: ['planning', 'coverage', 'requirements', 'برنامه ریزی داده', 'نیازمندی ها'],
    matchPatterns: [],
    layoutFamily: 'dense',
  },
  {
    id: 'future-governance',
    labelKey: 'navigation.dataGovernance',
    section: 'workspace',
    icon: ShieldCheck,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'not_implemented',
    searchAliases: ['governance', 'glossary', 'lineage', 'حاکمیت داده', 'واژه نامه', 'تبار داده'],
    matchPatterns: [],
    layoutFamily: 'canvas',
  },
  {
    id: 'future-reports',
    labelKey: 'navigation.reports',
    section: 'workspace',
    icon: Activity,
    allowedAudiences: ['internal'],
    supportedModes: ['connected', 'preview'],
    availability: 'not_implemented',
    searchAliases: ['reports', 'گزارش ها'],
    matchPatterns: [],
    layoutFamily: 'editorial',
  },
  // Customer shell (E07) — strictly separate experience
  {
    id: 'customer-home',
    labelKey: 'customerNav.home',
    section: 'customer',
    to: '/overview',
    icon: Home,
    allowedAudiences: ['external'],
    supportedModes: ['preview'],
    availability: 'preview_only',
    searchAliases: ['home', 'portal', 'خانه', 'پرتال'],
    matchPatterns: ['/', '/overview'],
    layoutFamily: 'customer',
  },
]

export interface ResolvedNavItem extends NavDestination {
  resolvedTo: string
}

export interface ResolveNavInput {
  audience: NavAudience
  runtimeMode: NavRuntimeMode
  profile: ExperienceProfileId
  permissions?: string[]
  workspaceId?: string
  projectId?: string
}

function buildProjectUrl(destId: string, workspaceId: string, projectId: string): string {
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  switch (destId) {
    case 'project-overview':
      return base
    case 'project-catalog':
      return `${base}/catalog`
    case 'project-acquisition':
      return `${base}/acquisitions`
    case 'project-processing':
      return `${base}/pipelines`
    case 'project-quality':
      return `${base}/quality`
    case 'project-products':
      return `${base}/products`
    case 'project-operations':
      return `${base}/operations`
    case 'project-storage':
      return `${base}/storage`
    default:
      return base
  }
}

export function isDestinationVisible(dest: NavDestination, input: ResolveNavInput): boolean {
  if (!dest.allowedAudiences.includes(input.audience)) return false
  if (!dest.supportedModes.includes(input.runtimeMode)) return false
  if (dest.availability === 'forbidden' || dest.availability === 'not_implemented' || dest.availability === 'unavailable') {
    return false
  }
  if (dest.availability === 'preview_only' && input.runtimeMode !== 'preview') {
    return false
  }
  if (dest.requiredPermissions && dest.requiredPermissions.length > 0) {
    const granted = input.permissions ?? []
    if (!dest.requiredPermissions.every((perm) => granted.includes(perm))) return false
  }
  if (dest.requiredContext === 'project' && (!input.workspaceId || !input.projectId)) {
    return false
  }
  if (dest.requiredContext === 'workspace' && !input.workspaceId) {
    return false
  }
  if (dest.profiles && !dest.profiles.includes(input.profile)) {
    return false
  }
  return true
}

function sortByProfile(items: ResolvedNavItem[], profile: ExperienceProfileId): ResolvedNavItem[] {
  return [...items].sort((a, b) => {
    const orderA = a.profileOrder?.[profile] ?? 99
    const orderB = b.profileOrder?.[profile] ?? 99
    return orderA - orderB
  })
}

export function resolveNavigation(input: ResolveNavInput) {
  const resolveUrl = (d: NavDestination): string | null => {
    if (d.requiredContext === 'project' && input.workspaceId && input.projectId) {
      return buildProjectUrl(d.id, input.workspaceId, input.projectId)
    }
    return d.to ?? null
  }

  const visible = NAV_DESTINATIONS
    .filter((d) => isDestinationVisible(d, input))
    .map((d): ResolvedNavItem | null => {
      const resolvedTo = resolveUrl(d)
      if (!resolvedTo) return null
      return { ...d, resolvedTo }
    })
    .filter((d): d is ResolvedNavItem => d !== null)

  return {
    personal: sortByProfile(visible.filter((d) => d.section === 'personal'), input.profile),
    workspace: sortByProfile(visible.filter((d) => d.section === 'workspace'), input.profile),
    project: sortByProfile(visible.filter((d) => d.section === 'project'), input.profile),
    admin: sortByProfile(visible.filter((d) => d.section === 'admin'), input.profile),
    customer: sortByProfile(visible.filter((d) => d.section === 'customer'), input.profile),
    allCommandItems: visible,
  }
}

export interface ContextualTabDefinition {
  id: string
  labelKey: string
  to: string
  end?: boolean
}

/**
 * Shared contextual navigation architecture for multi-facet entities.
 * Only real, implemented destinations are returned for rendering.
 */
export function resolveProjectContextTabs(workspaceId: string, projectId: string): ContextualTabDefinition[] {
  const base = `/workspaces/${workspaceId}/projects/${projectId}`
  return [
    { id: 'overview', labelKey: 'navigation.projectOverview', to: base, end: true },
    { id: 'catalog', labelKey: 'navigation.catalog', to: `${base}/catalog` },
    { id: 'acquisition', labelKey: 'navigation.acquisition', to: `${base}/acquisitions` },
    { id: 'processing', labelKey: 'navigation.processing', to: `${base}/pipelines` },
    { id: 'quality', labelKey: 'navigation.quality', to: `${base}/quality` },
    { id: 'products', labelKey: 'navigation.products', to: `${base}/products` },
    { id: 'operations', labelKey: 'navigation.operations', to: `${base}/operations` },
    { id: 'storage', labelKey: 'navigation.storage', to: `${base}/storage` },
  ]
}

export const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isTechnicalId(value: string): boolean {
  return UUID_PATTERN.test(value) || /^(ws|proj|asset|src|req|prd|tsk|ver|del|pver)-[a-z0-9-]+$/i.test(value)
}

export interface ResolvedBreadcrumb {
  label: string
  to?: string
}

export function resolveBreadcrumbs(params: {
  pathname: string
  workspaceId?: string
  projectId?: string
  workspaceName?: string | null
  projectName?: string | null
  entityName?: string | null
  fromContext?: string | null
  t: (key: string) => string
}): ResolvedBreadcrumb[] {
  const { pathname, workspaceId, projectId, workspaceName, projectName, entityName, fromContext, t } = params
  const crumbs: ResolvedBreadcrumb[] = []

  if (pathname === '/' || pathname === '/overview') {
    return [{ label: t('navigation.home') }]
  }
  if (pathname === '/my-work') {
    return [{ label: t('navigation.home'), to: '/overview' }, { label: t('navigation.myWork') }]
  }
  if (pathname === '/inbox') {
    return [{ label: t('navigation.home'), to: '/overview' }, { label: t('navigation.inbox') }]
  }
  if (pathname === '/decisions') {
    return [{ label: t('navigation.inbox'), to: '/inbox' }, { label: t('navigation.decisions') }]
  }
  if (pathname === '/calendar') {
    return [{ label: t('navigation.home'), to: '/overview' }, { label: t('navigation.calendar') }]
  }
  if (pathname === '/bookmarks') {
    return [{ label: t('navigation.home'), to: '/overview' }, { label: t('navigation.bookmarks') }]
  }
  if (pathname === '/notifications') {
    return [{ label: t('navigation.home'), to: '/overview' }, { label: t('navigation.notifications') }]
  }
  if (pathname === '/projects') {
    return [{ label: t('navigation.projects') }]
  }
  if (pathname === '/catalog') {
    return [{ label: t('navigation.dataAssets') }]
  }
  if (pathname === '/sources') {
    return [{ label: t('navigation.sourceAtlas') }]
  }
  if (pathname.startsWith('/sources/')) {
    return [
      { label: t('navigation.sourceAtlas'), to: '/sources' },
      { label: entityName && !isTechnicalId(entityName) ? entityName : t('navigation.sourceAtlas') },
    ]
  }
  if (pathname === '/publishers') {
    return [
      { label: t('navigation.sourceAtlas'), to: '/sources' },
      { label: t('navigation.publishers') },
    ]
  }
  if (pathname === '/admin') {
    return [{ label: t('navigation.administration') }]
  }
  if (pathname === '/workspaces') {
    return [{ label: t('navigation.workspaces') }]
  }

  if (workspaceId) {
    if (fromContext === 'catalog' && pathname.includes('/catalog/')) {
      crumbs.push({ label: t('navigation.dataAssets'), to: '/catalog' })
    } else {
      crumbs.push({ label: t('navigation.workspaces'), to: '/workspaces' })
      const safeWs = workspaceName && !isTechnicalId(workspaceName) ? workspaceName : t('common.workspace')
      crumbs.push({ label: safeWs, to: projectId ? `/workspaces/${workspaceId}` : undefined })
    }

    if (projectId) {
      if (fromContext !== 'catalog') {
        const safeProj = projectName && !isTechnicalId(projectName) ? projectName : t('common.project')
        crumbs.push({
          label: safeProj,
          to: pathname !== `/workspaces/${workspaceId}/projects/${projectId}`
            ? `/workspaces/${workspaceId}/projects/${projectId}`
            : undefined,
        })
      }

      if (pathname.includes('/catalog')) {
        if (fromContext !== 'catalog') {
          crumbs.push({
            label: t('navigation.catalog'),
            to: entityName ? `/workspaces/${workspaceId}/projects/${projectId}/catalog` : undefined,
          })
        }
        if (entityName && !isTechnicalId(entityName)) {
          crumbs.push({ label: entityName })
        }
      } else if (pathname.includes('/acquisitions')) {
        crumbs.push({ label: t('navigation.acquisition') })
      } else if (pathname.includes('/pipelines') || pathname.includes('/transformations') || pathname.includes('/gold-studio') || pathname.includes('/schedules')) {
        crumbs.push({ label: t('navigation.processing') })
      } else if (pathname.includes('/quality')) {
        crumbs.push({ label: t('navigation.quality') })
      } else if (pathname.includes('/products')) {
        crumbs.push({ label: t('navigation.products') })
      } else if (pathname.includes('/operations') || pathname.includes('/crawls')) {
        crumbs.push({ label: t('navigation.operations') })
      } else if (pathname.includes('/storage')) {
        crumbs.push({ label: t('navigation.storage') })
      }
    }
  }

  return crumbs
}

export function matchLayoutFamily(pathname: string): LayoutFamily {
  if (pathname === '/' || pathname === '/overview' || pathname.startsWith('/workspaces')) {
    if (/\/(pipelines|transformations|gold-studio)/.test(pathname)) return 'workspace-full'
    if (/\/projects\/[^/]+\/(catalog|quality|operations|crawls)/.test(pathname)) return 'dense'
    if (/\/projects\/[^/]+\/acquisitions/.test(pathname)) return 'focused-form'
    if (/\/projects\/[^/]+/.test(pathname)) return 'detail'
    return 'editorial'
  }
  if (pathname === '/calendar') return 'timeline'
  if (pathname === '/bookmarks' || pathname === '/notifications' || pathname === '/publishers') return 'editorial'
  if (
    pathname === '/catalog' ||
    pathname === '/sources' ||
    pathname === '/projects' ||
    pathname === '/my-work' ||
    pathname === '/inbox' ||
    pathname === '/decisions'
  ) {
    return 'dense'
  }
  return 'detail'
}
