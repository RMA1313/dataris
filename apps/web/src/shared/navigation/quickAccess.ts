export type QuickAccessKind =
  | 'project'
  | 'workspace'
  | 'asset'
  | 'source'
  | 'page'
  | 'team'
  | 'person'
  | 'work_item'
  | 'review'
  | 'decision'

export interface QuickAccessItem {
  id: string
  kind: QuickAccessKind
  title: string
  to: string
  subtitle?: string
  updatedAt: number
}

interface QuickAccessBucket {
  pinned: QuickAccessItem[]
  recent: QuickAccessItem[]
}

const STORAGE_PREFIX = 'dataris:prefs:quick-access:v1:'
const MAX_PINNED = 40
const MAX_RECENT = 24

function emptyBucket(): QuickAccessBucket {
  return { pinned: [], recent: [] }
}

function getKey(userId: string): string {
  return `${STORAGE_PREFIX}${userId}`
}

function readBucket(userId: string): QuickAccessBucket {
  if (!userId || typeof localStorage === 'undefined') return emptyBucket()
  try {
    const raw = localStorage.getItem(getKey(userId))
    if (!raw) return emptyBucket()
    const parsed = JSON.parse(raw) as Partial<QuickAccessBucket>
    return {
      pinned: Array.isArray(parsed.pinned) ? parsed.pinned.filter(isValidItem) : [],
      recent: Array.isArray(parsed.recent) ? parsed.recent.filter(isValidItem) : [],
    }
  } catch {
    return emptyBucket()
  }
}

function writeBucket(userId: string, bucket: QuickAccessBucket): void {
  if (!userId || typeof localStorage === 'undefined') return
  try {
    localStorage.setItem(getKey(userId), JSON.stringify(bucket))
  } catch {
    // Ignore storage errors
  }
}

function isValidItem(item: unknown): item is QuickAccessItem {
  if (!item || typeof item !== 'object') return false
  const rec = item as Record<string, unknown>
  return (
    typeof rec.id === 'string' &&
    typeof rec.kind === 'string' &&
    typeof rec.title === 'string' &&
    typeof rec.to === 'string' &&
    rec.to.startsWith('/') &&
    !rec.to.startsWith('//') &&
    typeof rec.updatedAt === 'number'
  )
}

export function loadQuickAccess(userId: string): QuickAccessBucket {
  return readBucket(userId)
}

export function togglePinnedItem(
  userId: string,
  item: Omit<QuickAccessItem, 'updatedAt'>,
): QuickAccessBucket {
  const bucket = readBucket(userId)
  const exists = bucket.pinned.some((p) => p.kind === item.kind && p.id === item.id)
  if (exists) {
    bucket.pinned = bucket.pinned.filter((p) => !(p.kind === item.kind && p.id === item.id))
  } else {
    const entry: QuickAccessItem = { ...item, updatedAt: Date.now() }
    bucket.pinned = [entry, ...bucket.pinned].slice(0, MAX_PINNED)
  }
  writeBucket(userId, bucket)
  return bucket
}

export function removePinnedItem(userId: string, kind: QuickAccessKind, id: string): QuickAccessBucket {
  const bucket = readBucket(userId)
  bucket.pinned = bucket.pinned.filter((p) => !(p.kind === kind && p.id === id))
  writeBucket(userId, bucket)
  return bucket
}

export function isItemPinned(userId: string, kind: QuickAccessKind, id: string): boolean {
  return readBucket(userId).pinned.some((p) => p.kind === kind && p.id === id)
}

export function recordRecentItem(
  userId: string,
  item: Omit<QuickAccessItem, 'updatedAt'>,
): QuickAccessBucket {
  const bucket = readBucket(userId)
  const filtered = bucket.recent.filter((r) => !(r.kind === item.kind && r.id === item.id))
  bucket.recent = [{ ...item, updatedAt: Date.now() }, ...filtered].slice(0, MAX_RECENT)
  writeBucket(userId, bucket)
  return bucket
}

export function removeRecentItem(userId: string, kind: QuickAccessKind, id: string): QuickAccessBucket {
  const bucket = readBucket(userId)
  bucket.recent = bucket.recent.filter((r) => !(r.kind === kind && r.id === id))
  writeBucket(userId, bucket)
  return bucket
}

export function clearRecentItems(userId: string): QuickAccessBucket {
  const bucket = readBucket(userId)
  bucket.recent = []
  writeBucket(userId, bucket)
  return bucket
}

/**
 * Filters pinned/recent items so revoked or inaccessible entities never remain usable.
 * Passing null for an allowed-ID set skips filtering for that entity kind (e.g. when list is still loading).
 */
export function filterAuthorizedQuickAccess(
  bucket: QuickAccessBucket,
  allowed: {
    workspaceIds?: Set<string> | null
    projectIds?: Set<string> | null
    assetIds?: Set<string> | null
    sourceIds?: Set<string> | null
  },
): QuickAccessBucket {
  const isAllowed = (item: QuickAccessItem): boolean => {
    if (item.kind === 'workspace' && allowed.workspaceIds) return allowed.workspaceIds.has(item.id)
    if (item.kind === 'project' && allowed.projectIds) return allowed.projectIds.has(item.id)
    if (item.kind === 'asset' && allowed.assetIds) return allowed.assetIds.has(item.id)
    if (item.kind === 'source' && allowed.sourceIds) return allowed.sourceIds.has(item.id)
    return true
  }
  return {
    pinned: bucket.pinned.filter(isAllowed),
    recent: bucket.recent.filter(isAllowed),
  }
}
