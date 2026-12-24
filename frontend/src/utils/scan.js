import { useEffect } from "react";

// While any CV is still being scanned, re-fetch the list every few seconds
// so its badge turns to "clean" (or "blocked") without a manual refresh.
export function usePollWhilePending(applications, reload, intervalMs = 4000) {
  const anyPending = (applications || []).some((a) => a.cv_scan_status === "pending");
  useEffect(() => {
    if (!anyPending) return undefined;
    const id = setInterval(() => reload().catch(() => {}), intervalMs);
    return () => clearInterval(id);
  }, [anyPending, reload, intervalMs]);
}
