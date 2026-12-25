import { useEffect, useRef, useState } from "react";

const ROOT = "/qualtrack";
export const QUALITY = ROOT + "/quality";
export const SHOP_PATH = ROOT + "/shops/";

export function isQualtrackPath(pathname) {
  return pathname === ROOT || pathname.startsWith(ROOT + "/");
}

export function onePagerPath(id, shop) {
  return (shop ? SHOP_PATH + shop : ROOT) + "/complaints/" + id + "/one-pager";
}

function readLocation() {
  return window.location.pathname + window.location.search;
}

function routeFor(location) {
  const url = new URL(location, window.location.origin);
  const path = url.pathname.replace(/\/$/, "");
  const pager = path.match(/^\/qualtrack(?:\/shops\/([^/]+))?\/complaints\/(\d+)\/one-pager$/);
  const complaintId = pager ? Number(pager[2]) : null;
  const showInsights = path === ROOT + "/insights";
  const showShop = path.startsWith(SHOP_PATH);
  const legacyQueue = path === ROOT + "/tasks";
  const showQuality = legacyQueue || path === QUALITY || path.startsWith(QUALITY + "/");
  const shop = pager ? pager[1] ?? null : showShop ? path.slice(SHOP_PATH.length) : legacyQueue ? url.searchParams.get("shop") :
    showQuality && path.startsWith(QUALITY + "/") ? path.slice(QUALITY.length + 1) : null;
  return { showInsights, showShop, showQuality, shop, complaintId };
}

function canLeave() {
  return window.dispatchEvent(new Event("qualtrack:before-navigate", { cancelable: true }));
}

export function useQualtrackNavigation() {
  const [location, setLocation] = useState(readLocation);
  const current = useRef({ url: location, index: window.history.state?.qualtrackIndex ?? 0 });

  useEffect(() => {
    window.history.replaceState({ ...window.history.state, qualtrackIndex: current.current.index }, "");
    function pop(event) {
      const url = readLocation();
      if (url === current.current.url) return;
      const index = event.state?.qualtrackIndex;
      if (index !== undefined && !canLeave()) {
        window.history.go(current.current.index - index);
        return;
      }
      current.current = { url, index: index ?? 0 };
      setLocation(url);
    }
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);

  function navigate(event) {
    const link = event.target.closest?.("a[href]");
    if (!link || event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
        link.target || link.hasAttribute("download")) return;
    const url = new URL(link.href);
    if (url.origin !== window.location.origin || !isQualtrackPath(url.pathname) || url.hash) return;
    event.preventDefault();
    const next = url.pathname + url.search;
    if (next === current.current.url || !canLeave()) return;
    const index = current.current.index + 1;
    window.history.pushState({ qualtrackIndex: index }, "", next);
    current.current = { url: next, index };
    setLocation(next);
    window.scrollTo(0, 0);
  }

  return { ...routeFor(location), navigate };
}
