/** Leaving with a full page load: everything that this tab holds in memory is gone. */
export const page = {
  /** True once we leave on purpose; unsaved changes then do not hold the page back. */
  leaving: false,
  go(path: string) {
    page.leaving = true;
    window.location.assign(path);
  },
  /** Opens an address that is still to come in a new tab. The tab opens at once, because browsers
   * block one that does not directly follow a click. */
  async openTab(address: Promise<string>) {
    const tab = window.open("", "_blank");
    try {
      const path = await address;
      if (!tab) return page.go(path);
      tab.opener = null; // the new page cannot reach back
      tab.location.replace(path);
    } catch (error) {
      tab?.close();
      throw error;
    }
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
