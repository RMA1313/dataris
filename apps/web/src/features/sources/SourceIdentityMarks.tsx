const TONES = [
  { bg: 'color-mix(in srgb, #1d4ed8 10%, var(--surface))', border: 'color-mix(in srgb, #1d4ed8 28%, var(--border))', fg: '#1e40af' },
  { bg: 'color-mix(in srgb, #0f766e 10%, var(--surface))', border: 'color-mix(in srgb, #0f766e 28%, var(--border))', fg: '#115e59' },
  { bg: 'color-mix(in srgb, #6d28d9 10%, var(--surface))', border: 'color-mix(in srgb, #6d28d9 26%, var(--border))', fg: '#5b21b6' },
  { bg: 'color-mix(in srgb, #b45309 10%, var(--surface))', border: 'color-mix(in srgb, #b45309 28%, var(--border))', fg: '#92400e' },
  { bg: 'color-mix(in srgb, #334155 10%, var(--surface))', border: 'color-mix(in srgb, #334155 26%, var(--border))', fg: '#334155' },
  { bg: 'color-mix(in srgb, #047857 10%, var(--surface))', border: 'color-mix(in srgb, #047857 28%, var(--border))', fg: '#065f46' },
]

function hashKey(input: string): number {
  let h = 2166136261
  for (let i = 0; i < input.length; i += 1) {
    h ^= input.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return Math.abs(h)
}

function buildMonogram(name: string, acronym?: string | null): string {
  if (acronym && acronym.trim().length > 0 && acronym.trim().length <= 4) {
    return acronym.trim().toUpperCase()
  }
  const clean = name.replace(/[()[\].,/]/g, ' ').trim()
  if (!clean) return '؟'
  const words = clean.split(/\s+/).filter(Boolean)
  if (words.length >= 2) {
    return `${words[0][0]}${words[1][0]}`.toUpperCase()
  }
  return clean.slice(0, 2).toUpperCase()
}

/**
 * Deterministic original monogram mark for publishers/sources (distinct from WorkspaceMark).
 * Zero external logo APIs or remote image requests.
 */
export function PublisherMonogram({
  seed,
  name,
  acronym,
  unknown = false,
  size = 'sm',
}: {
  seed: string
  name: string
  acronym?: string | null
  unknown?: boolean
  size?: 'sm' | 'lg'
}) {
  if (unknown) {
    return (
      <span
        className={`sa-pub-mark${size === 'lg' ? ' is-lg' : ''}`}
        aria-hidden="true"
        title="ناشر نامشخص"
      >
        ؟
      </span>
    )
  }
  const tone = TONES[hashKey(seed || name) % TONES.length]
  return (
    <span
      className={`sa-pub-mark${size === 'lg' ? ' is-lg' : ''}`}
      style={{ background: tone.bg, borderColor: tone.border, color: tone.fg }}
      aria-hidden="true"
    >
      {buildMonogram(name, acronym)}
    </span>
  )
}
