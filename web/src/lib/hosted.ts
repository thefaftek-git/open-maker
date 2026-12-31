import { useSyncExternalStore } from "react";

/**
 * Somebody else offers a changed version, under a name of their own (TRADEMARKS.md). The page is built with it: `VITE_CALLED="The Workshop"` (`vite.config.ts`
 * puts it wherever our name stands). Then nothing leads to our shop or to our app, and the settings say what it is based on. Empty when it is ours.
 */
export const CALLED: string = (import.meta.env.VITE_CALLED as string | undefined) ?? "";
/** Our name where it has to stay ours. The space in it is one that doesn't break, so it is not replaced. */
export const BASED_ON = CALLED ? "Open\u00a0Maker" : "Open Maker";

/** Whoever gives the page on a server writes it into its first line, so that it is known before anything answers. */
let is = document.documentElement.dataset.hosted !== undefined;
const hearing = new Set<() => void>();

/** Open Maker runs on a server, and not on the computer that shows this page. `/api/health` says so (`open_maker/hosted.py`). */
export const isHosted = () => is;

/** The page was there before its Open Maker: whoever stands in front gave it, and wrote into its first line what it has to know. */
export const isAhead = () => document.documentElement.dataset.version !== undefined;

export function setHosted(now: boolean) {
  if (now === is) return;
  is = now;
  for (const tell of hearing) tell();
}

const listen = (tell: () => void) => {
  hearing.add(tell);
  return () => void hearing.delete(tell);
};
export const useHosted = () => useSyncExternalStore(listen, isHosted);
