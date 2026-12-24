export type UiDensity = 'comfortable' | 'compact'

const SIDEBAR_KEY = 'dataris:prefs:sidebar-collapsed'
const DENSITY_KEY = 'dataris:prefs:density'
const EXPERIENCE_PREFIX = 'dataris:prefs:experience:v1:'

function safeGet(key: string): string | null {
  try {
    return typeof localStorage !== 'undefined' ? localStorage.getItem(key) : null
  } catch {
    return null
  }
}

function safeSet(key: string, value: string): void {
  try {
    if (typeof localStorage !== 'undefined') localStorage.setItem(key, value)
  } catch {
    // Ignore storage quota or sandbox errors
  }
}

export function loadSidebarCollapsed(): boolean {
  return safeGet(SIDEBAR_KEY) === 'true'
}

export function saveSidebarCollapsed(collapsed: boolean): void {
  safeSet(SIDEBAR_KEY, collapsed ? 'true' : 'false')
}

export function loadUiDensity(): UiDensity {
  return safeGet(DENSITY_KEY) === 'compact' ? 'compact' : 'comfortable'
}

export function saveUiDensity(density: UiDensity): void {
  safeSet(DENSITY_KEY, density)
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.density = density
  }
}

export function applyUiDensity(density: UiDensity): void {
  if (typeof document !== 'undefined') {
    document.documentElement.dataset.density = density
  }
}

export function loadPreferredExperience(userId: string): string | null {
  if (!userId) return null
  return safeGet(`${EXPERIENCE_PREFIX}${userId}`)
}

export function savePreferredExperience(userId: string, profileId: string): void {
  if (!userId) return
  safeSet(`${EXPERIENCE_PREFIX}${userId}`, profileId)
}
