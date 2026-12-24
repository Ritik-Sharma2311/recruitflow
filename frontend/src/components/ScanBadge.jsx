// A CV can only be downloaded once the malware scan has cleared it.
const BADGES = {
  none: { text: "No CV", className: "" },
  pending: { text: "Scanning CV", className: "pill-warning" },
  infected: { text: "Malware found", className: "pill-danger" },
  failed: { text: "Scan failed", className: "pill-danger" },
};

const REASONS = {
  none: "This applicant didn't attach a CV.",
  pending: "This CV is still being scanned for viruses.",
  infected: "This CV was blocked because malware was detected in it.",
  failed: "This CV could not be scanned, so it can't be downloaded.",
};

export const isCvReady = (app) => (app.cv_scan_status || "clean") === "clean" && app.has_cv !== false;
export const cvBlockedReason = (app) => REASONS[app.cv_scan_status] || (app.has_cv === false ? REASONS.none : "");

export default function ScanBadge({ status }) {
  const badge = BADGES[status];
  if (!badge) return null;
  return <span className={`pill pill-dot ${badge.className}`}>{badge.text}</span>;
}
