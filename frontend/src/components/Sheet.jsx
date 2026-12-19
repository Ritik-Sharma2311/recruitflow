import { useEffect } from "react";
import { createPortal } from "react-dom";
import Icon from "./Icon";

// Modal dialog (variant="modal") or slide-over panel (variant="drawer").
// Closes on Escape and backdrop click, and locks page scroll while open.
// Rendered into <body> so animated/transformed page containers can't clip
// or offset the fixed-position overlay.
export default function Sheet({ open, onClose, title, subtitle, children, footer, variant = "modal" }) {
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = previous;
    };
  }, [open, onClose]);

  if (!open) return null;

  return createPortal(
    <div className="backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={variant} role="dialog" aria-modal="true" aria-label={title}>
        <div className="sheet-header">
          <div>
            <h2>{title}</h2>
            {subtitle && <p className="muted small" style={{ marginTop: "0.25rem" }}>{subtitle}</p>}
          </div>
          <button type="button" className="btn btn-ghost btn-icon" onClick={onClose} aria-label="Close">
            <Icon name="x" />
          </button>
        </div>
        <div className="sheet-body">{children}</div>
        {footer && <div className="sheet-footer">{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}
