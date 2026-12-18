import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function Signup() {
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    role: "candidate",
    company_name: "",
  });
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const { signup } = useAuth();
  const navigate = useNavigate();

  function update(field) {
    return (e) => setForm({ ...form, [field]: e.target.value });
  }

  async function handleSubmit(e) {
    e.preventDefault();
    setError("");
    try {
      await signup(form);
      setDone(true);
      setTimeout(() => navigate("/login"), 1200);
    } catch (err) {
      setError(err.response?.data?.detail || "Signup failed.");
    }
  }

  return (
    <div className="auth-card">
      <h2>Create account</h2>
      <form onSubmit={handleSubmit}>
        <label>
          I am a
          <select value={form.role} onChange={update("role")}>
            <option value="candidate">Candidate</option>
            <option value="recruiter">Recruiter</option>
          </select>
        </label>
        <label>
          Full name
          <input value={form.full_name} onChange={update("full_name")} required />
        </label>
        <label>
          Email
          <input type="email" value={form.email} onChange={update("email")} required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={form.password}
            onChange={update("password")}
            minLength={8}
            required
          />
        </label>
        {form.role === "recruiter" && (
          <label>
            Company name
            <input value={form.company_name} onChange={update("company_name")} />
          </label>
        )}
        {error && <p className="error">{error}</p>}
        {done && <p className="success">Account created! Redirecting to login...</p>}
        <button type="submit">Sign up</button>
      </form>
    </div>
  );
}
