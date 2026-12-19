import { Link } from "react-router-dom";
import Icon from "./Icon";

const FEATURES = [
  { icon: "kanban", text: "Drag-and-drop hiring pipeline" },
  { icon: "linkedin", text: "Jobs auto-posted to LinkedIn" },
  { icon: "shield", text: "Every CV virus-scanned before you open it" },
];

// Split-screen frame for login/signup: brand story on the left, form on the right.
export default function AuthShell({ children }) {
  return (
    <div className="auth">
      <section className="auth-panel">
        <Link to="/" className="brand">
          <span className="brand-mark">R</span>
          RecruitFlow
        </Link>

        <div>
          <h1>Hire faster. Hire safer.</h1>
          <p className="lead">
            Post a job once, share it everywhere, and move every candidate from
            “Applied” to “Hired” on one board.
          </p>
          <div className="auth-features">
            {FEATURES.map((f) => (
              <div key={f.text} className="auth-feature">
                <span className="ico"><Icon name={f.icon} size={18} /></span>
                {f.text}
              </div>
            ))}
          </div>
        </div>

        <p style={{ opacity: 0.75, fontSize: "0.85rem" }}>Built for recruiters and the people they hire.</p>

        <div className="float-card" aria-hidden="true">
          <div className="row" style={{ marginBottom: "0.4rem" }}>
            <Icon name="checkCircle" size={16} /> <strong>Moved to Interview</strong>
          </div>
          Priya S. · Backend Engineer
        </div>
        <div className="float-card two" aria-hidden="true">
          <div className="row" style={{ marginBottom: "0.4rem" }}>
            <Icon name="shield" size={16} /> <strong>CV scanned: clean</strong>
          </div>
          resume.pdf · 182 KB
        </div>
      </section>

      <section className="auth-form-wrap">{children}</section>
    </div>
  );
}
