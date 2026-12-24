import { SOURCES } from "../utils/source";
import Icon from "./Icon";

export default function SourceBadge({ source, demo }) {
  const s = SOURCES[source] || SOURCES.website;
  return (
    <span className="row" style={{ gap: "0.3rem" }}>
      <span className={`pill ${s.cls}`}><Icon name={s.icon} size={12} /> {s.label}</span>
      {demo && <span className="pill pill-warning" title="Made-up comment shown because LinkedIn is in mock mode">Demo</span>}
    </span>
  );
}
