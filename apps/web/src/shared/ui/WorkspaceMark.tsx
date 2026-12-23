/**
 * Deterministic, monochrome/mineral geometric identity mark for a workspace.
 * Purely presentational UI craft — never represents backend metadata.
 */
type MarkVariant = 0 | 1 | 2 | 3 | 4 | 5

function hashSeed(input: string): number {
  let hash = 2166136261
  for (let index = 0; index < input.length; index += 1) {
    hash ^= input.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return hash >>> 0
}

export function WorkspaceMark({
  seed,
  size = 32,
  className,
}: {
  seed: string
  size?: number
  className?: string
}) {
  const hash = hashSeed(seed || 'dataris')
  const variant = (hash % 6) as MarkVariant
  const rotation = ((hash >>> 4) % 4) * 90

  return (
    <span
      className={className ? `ws-mark ${className}` : 'ws-mark'}
      style={{ width: size, height: size }}
      aria-hidden="true"
    >
      <svg
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <g transform={variant === 2 || variant === 5 ? undefined : `rotate(${rotation} 16 16)`}>
          {variant === 0 && (
            <>
              <rect x="6" y="6" width="12" height="12" rx="1.5" stroke="currentColor" strokeWidth="1.5" />
              <rect x="14" y="14" width="12" height="12" rx="1.5" fill="var(--mark-accent)" fillOpacity="0.2" stroke="var(--mark-accent)" strokeWidth="1.5" />
            </>
          )}
          {variant === 1 && (
            <>
              <path d="M7 22V10C7 8.34 8.34 7 10 7H22" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              <rect x="13" y="13" width="12" height="12" rx="2" stroke="currentColor" strokeWidth="1.5" />
              <circle cx="19" cy="19" r="2.2" fill="var(--mark-accent)" />
            </>
          )}
          {variant === 2 && (
            <>
              <line x1="6" y1="10" x2="26" y2="10" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              <line x1="6" y1="16" x2="18" y2="16" stroke="var(--mark-accent)" strokeWidth="1.8" strokeLinecap="round" />
              <line x1="6" y1="22" x2="23" y2="22" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              <circle cx="24" cy="16" r="2" fill="var(--mark-accent)" />
            </>
          )}
          {variant === 3 && (
            <>
              <rect x="7" y="7" width="8" height="8" rx="1.2" fill="var(--mark-accent)" fillOpacity="0.24" stroke="var(--mark-accent)" strokeWidth="1.5" />
              <rect x="17" y="7" width="8" height="8" rx="1.2" stroke="currentColor" strokeWidth="1.4" />
              <rect x="7" y="17" width="8" height="8" rx="1.2" stroke="currentColor" strokeWidth="1.4" />
              <rect x="17" y="17" width="8" height="8" rx="1.2" stroke="currentColor" strokeWidth="1.4" strokeDasharray="2 2" />
            </>
          )}
          {variant === 4 && (
            <>
              <circle cx="16" cy="16" r="9.5" stroke="currentColor" strokeWidth="1.5" />
              <path d="M16 6.5A9.5 9.5 0 0 1 25.5 16H16V6.5Z" fill="var(--mark-accent)" fillOpacity="0.22" stroke="var(--mark-accent)" strokeWidth="1.4" strokeLinejoin="round" />
            </>
          )}
          {variant === 5 && (
            <>
              <path d="M6 21L13 14L18 19L26 11" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              <circle cx="13" cy="14" r="2" fill="var(--mark-surface)" stroke="currentColor" strokeWidth="1.5" />
              <circle cx="26" cy="11" r="2.2" fill="var(--mark-accent)" />
              <line x1="6" y1="25" x2="26" y2="25" stroke="currentColor" strokeOpacity="0.4" strokeWidth="1.2" strokeLinecap="round" />
            </>
          )}
        </g>
      </svg>
    </span>
  )
}
