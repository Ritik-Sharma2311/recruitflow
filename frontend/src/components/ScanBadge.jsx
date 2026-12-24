// A CV can only be downloaded once the malware scan has cleared it.
const BADGES = {
  pending: { text: "Scanning CV", className: "pill-warning" },
  infected: { text: "Malware found", className: "pill-danger" },
  failed: { text: "Scan failed", className: "pill-danger" },
};

const REASONS = {
  pending: "This CV is still being scanned for viruses.",
  infected: "This CV was blocked because malware was detected in it.",
  failed: "This CV could not be scanned, so it can't be downloaded.",
};

export const isCvReady = (app) => (app.cv_scan_status || "clean") === "clean";
export const cvBlockedReason = (app) => REASONS[app.cv_scan_status] || "";

export default function ScanBadge({ status }) {
  const badge = BADGES[status];
  if (!badge) return null;
  return <span className={`pill pill-dot ${badge.className}`}>{badge.text}</span>;
}
