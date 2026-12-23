/**
 * Validates external URLs for anchor links and redirects.
 * Allows only explicit http: and https: protocols.
 * Rejects javascript:, data:, vbscript:, file:, protocol-relative, and malformed URLs.
 */
export function safeExternalUrl(raw: string | null | undefined): string | null {
  if (typeof raw !== 'string') return null
  const trimmed = raw.trim()
  if (!trimmed || trimmed.startsWith('//')) return null
  try {
    const parsed = new URL(trimmed)
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return null
    }
    return parsed.href
  } catch {
    return null
  }
}

/**
 * Validates relative in-app navigation targets to prevent open redirects.
 * Allows only same-origin paths starting with a single "/" and excluding "/api/".
 */
export function safeInternalPath(raw: string | null | undefined, fallback = '/overview'): string {
  if (typeof raw !== 'string') return fallback
  const trimmed = raw.trim()
  if (
    !trimmed.startsWith('/') ||
    trimmed.startsWith('//') ||
    trimmed.startsWith('/api/') ||
    trimmed.includes('\\') ||
    trimmed.includes('\r') ||
    trimmed.includes('\n')
  ) {
    return fallback
  }
  return trimmed
}
