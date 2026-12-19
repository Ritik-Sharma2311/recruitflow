import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import AuthShell from "../components/AuthShell";
import Icon from "../components/Icon";
import PasswordInput from "../components/PasswordInput";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { errorMessage } from "../utils/format";

const ROLES = [
  { value: "candidate", icon: "user", title: "I'm job hunting", text: "Browse roles and apply with your CV" },
  { value: "recruiter", icon: "briefcase", title: "I'm hiring", text: "Post jobs and manage candidates" },
];

function passwordScore(pw) {
  let score = 0;
  if (pw.length >= 8) score += 1;
  if (pw.length >= 12) score += 1;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) score += 1;
  if (/\d/.test(pw) && /[^A-Za-z0-9]/.test(pw)) score += 1;
  return score;
}
const STRENGTH = [
  { label: "Too short", color: "var(--danger)" },
  { label: "Weak", color: "var(--danger)" },
  { label: "Okay", color: "var(--warning)" },
  { label: "Good", color: "var(--info)" },
  { label: "Strong", color: "var(--success)" },
];

export default function Signup() {
  const [form, setForm] = useState({ full_name: "", email: "", password: "", role: "candidate", company_name: "", headline: "" });
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const { signup } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value });
  const score = form.password ? (form.password.length < 8 ? 0 : passwordScore(form.password)) : -1;

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await signup(form);
      toast.success("Account created 🎉", "Log in with your new account.");
      navigate("/login");
    } catch (err) {
      setError(errorMessage(err, "Signup failed."));
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell>
      <form className="auth-form" onSubmit={handleSubmit}>
        <h2>Create your account</h2>
        <p className="sub">It takes less than a minute.</p>

        <div className="role-cards" role="radiogroup" aria-label="Account type">
          {ROLES.map((r) => (
            <button key={r.value} type="button" role="radio" aria-checked={form.role === r.value}
              className={`role-card ${form.role === r.value ? "active" : ""}`}
              onClick={() => setForm({ ...form, role: r.value })}>
              <span className="ico"><Icon name={r.icon} size={17} /></span>
              <strong>{r.title}</strong>
              <span>{r.text}</span>
            </button>
          ))}
        </div>

        <label className="field">
          <span className="field-label">Full name</span>
          <div className="input-icon">
            <Icon name="user" size={16} />
            <input className="input" value={form.full_name} onChange={update("full_name")} placeholder="Priya Sharma" required />
          </div>
        </label>

        {form.role === "recruiter" ? (
          <label className="field">
            <span className="field-label">Company name</span>
            <div className="input-icon">
              <Icon name="building" size={16} />
              <input className="input" value={form.company_name} onChange={update("company_name")} placeholder="Acme Corp" required />
            </div>
            <span className="field-hint">Shown on your job posts and LinkedIn posts.</span>
          </label>
        ) : (
          <label className="field">
            <span className="field-label">Headline <span className="faint">(optional)</span></span>
            <div className="input-icon">
              <Icon name="sparkles" size={16} />
              <input className="input" value={form.headline} onChange={update("headline")} placeholder="Frontend developer · 3 yrs React" />
            </div>
          </label>
        )}

        <label className="field">
          <span className="field-label">Email</span>
          <div className="input-icon">
            <Icon name="mail" size={16} />
            <input className="input" type="email" value={form.email} onChange={update("email")} placeholder="you@company.com" required />
          </div>
        </label>

        <label className="field">
          <span className="field-label">Password</span>
          <PasswordInput value={form.password} onChange={update("password")} placeholder="At least 8 characters" minLength={8} required />
          {score >= 0 && (
            <>
              <div className="strength" aria-hidden="true">
                {[0, 1, 2, 3].map((i) => (
                  <i key={i} style={{ background: i < Math.max(score, 1) ? STRENGTH[score].color : undefined }} />
                ))}
              </div>
              <span className="field-hint" style={{ color: STRENGTH[score].color }}>{STRENGTH[score].label}</span>
            </>
          )}
        </label>

        {error && (
          <div className="alert alert-danger" style={{ marginBottom: "1rem" }}>
            <Icon name="alert" size={18} /><span>{error}</span>
          </div>
        )}

        <button type="submit" className="btn btn-gradient btn-lg btn-block" disabled={loading}>
          {loading ? <span className="spinner" /> : <>Create account <Icon name="arrowRight" size={16} /></>}
        </button>

        <p className="muted small" style={{ textAlign: "center", marginTop: "1.5rem" }}>
          Already have an account? <Link to="/login">Log in</Link>
        </p>
      </form>
    </AuthShell>
  );
}
