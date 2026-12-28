/** Leaving with a full page load: everything that this tab holds in memory is gone. */
export const page = {
  /** True once we leave on purpose; unsaved changes then do not hold the page back. */
  leaving: false,
  go(path: string) {
    page.leaving = true;
    window.location.assign(path);
  },
  /** The page we leave cannot be reached with "Back". */
  replace(path: string) {
    page.leaving = true;
    window.location.replace(path);
  },
};

/** Where to go after signing in: only pages of this system, anything else is the start page
 * (AC-COM-15). Resolved like the browser does it, so "//x" and "/\t/x" do not slip through. */
export function safePath(next: string | null): string {
  if (!next?.startsWith("/")) return "/";
  try {
    const url = new URL(next, window.location.origin);
    if (url.origin === window.location.origin) return url.pathname + url.search + url.hash;
  } catch {
    // no address at all
  }
  return "/";
}

const CHANNEL = "mrp.session";

/** Tells the other tabs of this browser that somebody signed in or out. */
export function announceSessionChange() {
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage("changed");
  channel.close();
}

export function onSessionChange(listener: () => void): () => void {
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = listener;
  return () => channel.close();
}
