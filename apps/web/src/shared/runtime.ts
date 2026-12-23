/**
 * Returns true only when Vite was explicitly started with DATARIS_PREVIEW_MODE=true.
 * Never reads URL parameters, browser storage, or public VITE_* env variables.
 * Statically evaluates to false in production builds and connected mode.
 */
export function isPreviewMode(): boolean {
  return typeof __DATARIS_PREVIEW_MODE__ !== 'undefined' && __DATARIS_PREVIEW_MODE__ === true
}
