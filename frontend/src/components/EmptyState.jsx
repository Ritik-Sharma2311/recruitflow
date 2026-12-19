import Icon from "./Icon";

export default function EmptyState({ icon = "inbox", title, children, action }) {
  return (
    <div className="empty-state">
      <div className="empty-art"><Icon name={icon} size={32} /></div>
      <h3>{title}</h3>
      {children && <p className="muted">{children}</p>}
      {action && <div style={{ marginTop: "0.75rem" }}>{action}</div>}
    </div>
  );
}
