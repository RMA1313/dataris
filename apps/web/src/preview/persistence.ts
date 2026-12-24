import type { ScenarioKey, SimulationState } from './domain/types'
import { validateSimulationWorld } from './validation/integrity'

export const PREVIEW_STORAGE_KEY = 'dataris:preview:state'
export const PREVIEW_SCHEMA_VERSION = 1

export interface PersistedPreviewSnapshot {
  schemaVersion: number
  savedAt: string
  activePersonaUserId: string
  activeScenario: ScenarioKey
  dirty: boolean
  world: SimulationState['world']
}

interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/**
 * Saves synthetic simulation state to a strictly namespaced browser storage key.
 * Never stores real user sessions, tokens, or auth credentials, and NEVER
 * controls whether Preview Mode is activated.
 */
export function savePreviewSnapshot(state: SimulationState, storage?: StorageLike): boolean {
  const target = storage ?? (typeof sessionStorage !== 'undefined' ? sessionStorage : null)
  if (!target) return false
  try {
    const snapshot: PersistedPreviewSnapshot = {
      schemaVersion: PREVIEW_SCHEMA_VERSION,
      savedAt: state.world.simulationNow,
      activePersonaUserId: state.activePersonaUserId,
      activeScenario: state.activeScenario,
      dirty: state.dirty,
      world: state.world,
    }
    target.setItem(PREVIEW_STORAGE_KEY, JSON.stringify(snapshot))
    return true
  } catch {
    return false
  }
}

export function loadPreviewSnapshot(storage?: StorageLike): SimulationState | null {
  const target = storage ?? (typeof sessionStorage !== 'undefined' ? sessionStorage : null)
  if (!target) return null
  try {
    const raw = target.getItem(PREVIEW_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<PersistedPreviewSnapshot>
    if (
      !parsed ||
      parsed.schemaVersion !== PREVIEW_SCHEMA_VERSION ||
      typeof parsed.activePersonaUserId !== 'string' ||
      typeof parsed.activeScenario !== 'string' ||
      !parsed.world ||
      parsed.world.schemaVersion !== PREVIEW_SCHEMA_VERSION
    ) {
      target.removeItem(PREVIEW_STORAGE_KEY)
      return null
    }
    const check = validateSimulationWorld(parsed.world)
    if (!check.valid) {
      target.removeItem(PREVIEW_STORAGE_KEY)
      return null
    }
    return {
      world: parsed.world,
      activePersonaUserId: parsed.activePersonaUserId,
      activeScenario: parsed.activeScenario,
      dirty: Boolean(parsed.dirty),
    }
  } catch {
    try {
      target.removeItem(PREVIEW_STORAGE_KEY)
    } catch {
      // Ignore storage cleanup failures.
    }
    return null
  }
}

export function clearPreviewSnapshot(storage?: StorageLike): void {
  const target = storage ?? (typeof sessionStorage !== 'undefined' ? sessionStorage : null)
  if (!target) return
  try {
    target.removeItem(PREVIEW_STORAGE_KEY)
  } catch {
    // Ignore storage cleanup failures.
  }
}
