/**
 * A bookmark that sends the page being viewed to HireSense's "add a job" form.
 *
 * It carries only the page address — never page content — and opens the app in a
 * new tab, so it works on any job site without a browser extension.
 */
export function buildBookmarklet(appOrigin: string): string {
  const target = JSON.stringify(`${appOrigin}/dashboard/applications?add=`);
  return `javascript:void(window.open(${target}+encodeURIComponent(location.href)))`;
}
