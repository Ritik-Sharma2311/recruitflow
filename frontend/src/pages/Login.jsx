import { useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import AuthShell from "../components/AuthShell";
import Icon from "../components/Icon";
import PasswordInput from "../components/PasswordInput";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import { errorMessage } from "../utils/format";

export default function Login() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const { login, isAuthenticated } = useAuth();
  const toast = useToast();
  const navigate = useNavigate();

  if (isAuthenticated) return <Navigate to="/" replace />;

  async function handleSubmit(e) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const role = await login(email, password);
      toast.success("Welcome back!");
      navigate(role === "recruiter" ? "/recruiter" : "/jobs");
    } catch (err) {
      const status = err.response?.status;
      // Lockout and rate limiting are security features, so explain them
      // clearly instead of showing a generic error.
      if (status === 423) setError({ tone: "warning", icon: "lock", text: errorMessage(err) });
      else if (status === 429) setError({ tone: "warning", icon: "clock", text: "Too many login attempts. Please wait a minute and try again." });
      else setError({ tone: "danger", icon: "alert", text: errorMessage(err, "Login failed. Please try again.") });
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell>
      <form className="auth-form" onSubmit={handleSubmit}>
        <h2>Welcome back 👋</h2>
        <p className="sub">Log in to manage your hiring pipeline or track your applications.</p>

        <label className="field">
          <span className="field-label">Email</span>
          <div className="input-icon">
            <Icon name="mail" size={16} />
            <input className="input" type="email" placeholder="you@company.com" value={email}
              onChange={(e) => setEmail(e.target.value)} required autoFocus />
          </div>
        </label>

        <label className="field">
          <span className="field-label">Password</span>
          <PasswordInput value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Your password" required />
        </label>

        {error && (
          <div className={`alert alert-${error.tone}`} style={{ marginBottom: "1rem" }}>
            <Icon name={error.icon} size={18} />
            <span>{error.text}</span>
          </div>
        )}

        <button type="submit" className="btn btn-gradient btn-lg btn-block" disabled={loading}>
          {loading ? <span className="spinner" /> : <>Log in <Icon name="arrowRight" size={16} /></>}
        </button>

        <p className="muted small" style={{ textAlign: "center", marginTop: "1.5rem" }}>
          New to RecruitFlow? <Link to="/signup">Create an account</Link>
        </p>
        <p className="faint small row" style={{ justifyContent: "center", marginTop: "1rem" }}>
          <Icon name="shield" size={14} /> Protected by account lockout and rate limiting
        </p>
      </form>
    </AuthShell>
  );
}
