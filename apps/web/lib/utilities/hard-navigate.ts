/**
 * Full page load (not client-side navigation). Used deliberately whenever the
 * active workspace changes: every React tree, cache and in-flight request from
 * the previous workspace is discarded, so no tenant data can survive a switch.
 */
export function hardNavigate(path: string): void {
  window.location.assign(path);
}
