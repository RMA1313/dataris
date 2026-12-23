import { describe, expect, it } from 'vitest'
import { safeExternalUrl, safeInternalPath } from './url'

describe('safeExternalUrl', () => {
  it('allows http and https URLs', () => {
    expect(safeExternalUrl('https://example.org/data.csv')).toBe('https://example.org/data.csv')
    expect(safeExternalUrl('http://example.org/path?a=1#top')).toBe('http://example.org/path?a=1#top')
  })

  it('rejects dangerous and unsupported URL schemes', () => {
    expect(safeExternalUrl('javascript:alert(1)')).toBeNull()
    expect(safeExternalUrl('JAVASCRIPT:alert(1)')).toBeNull()
    expect(safeExternalUrl('data:text/html,<script>alert(1)</script>')).toBeNull()
    expect(safeExternalUrl('vbscript:msgbox(1)')).toBeNull()
    expect(safeExternalUrl('file:///etc/passwd')).toBeNull()
    expect(safeExternalUrl('ftp://example.org/file')).toBeNull()
  })

  it('rejects empty, relative, or malformed values', () => {
    expect(safeExternalUrl('')).toBeNull()
    expect(safeExternalUrl('   ')).toBeNull()
    expect(safeExternalUrl('/relative/path')).toBeNull()
    expect(safeExternalUrl('//evil.example/path')).toBeNull()
    expect(safeExternalUrl('not a url')).toBeNull()
  })
})

describe('safeInternalPath', () => {
  it('allows root-relative internal paths', () => {
    expect(safeInternalPath('/workspaces/w1/projects/p1')).toBe('/workspaces/w1/projects/p1')
    expect(safeInternalPath('/overview?tab=status#top')).toBe('/overview?tab=status#top')
  })

  it('rejects open redirects and malformed values', () => {
    expect(safeInternalPath('https://evil.example', '/overview')).toBe('/overview')
    expect(safeInternalPath('//evil.example/phish', '/overview')).toBe('/overview')
    expect(safeInternalPath('/\\evil.example', '/overview')).toBe('/overview')
    expect(safeInternalPath('javascript:alert(1)', '/overview')).toBe('/overview')
    expect(safeInternalPath('', '/overview')).toBe('/overview')
    expect(safeInternalPath(null, '/overview')).toBe('/overview')
  })
})
