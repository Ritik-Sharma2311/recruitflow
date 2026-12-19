import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";

export default function RecruiterDashboard() {
  const [jobs, setJobs] = useState([]);
  const [overview, setOverview] = useState(null);
  const [form, setForm] = useState({ title: "", description: "", location: "", employment_type: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function loadJobs() {
    const { data } = await api.get("/api/jobs/mine");
    setJobs(data);
  }

  async function loadOverview() {
    const { data } = await api.get("/api/analytics/overview");
    setOverview(data);
  }

  useEffect(() => {
    loadJobs();
    loadOverview();
  }, []);

  function update(field) {
    return (e) => setForm({ ...form, [field]: e.target.value });
  }

  async function handleCreateJob(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      await api.post("/api/jobs", form);
      setNotice("Job posted ✅ It's being shared on LinkedIn automatically. Open the job to see the post.");
      setForm({ title: "", description: "", location: "", employment_type: "" });
      loadJobs();
      loadOverview();
    } catch (err) {
      setError(err.response?.data?.detail || "Could not create job.");
    }
  }

  return (
    <div className="page">
      <h2>Recruiter Dashboard</h2>

      {overview && (
        <div className="stats-row">
          <div className="stat-card">
            <span className="stat-value">{overview.total_jobs}</span>
            <span className="stat-label">Jobs posted</span>
          </div>
          <div className="stat-card">
            <span className="stat-value">{overview.total_applications}</span>
            <span className="stat-label">Total applications</span>
          </div>
        </div>
      )}

      <section className="card">
        <h3>Post a new job</h3>
        <form onSubmit={handleCreateJob}>
          <label>
            Title
            <input value={form.title} onChange={update("title")} required />
          </label>
          <label>
            Description
            <textarea value={form.description} onChange={update("description")} rows={4} required />
          </label>
          <label>
            Location
            <input value={form.location} onChange={update("location")} />
          </label>
          <label>
            Employment type
            <input
              value={form.employment_type}
              onChange={update("employment_type")}
              placeholder="full-time / contract / intern"
            />
          </label>
          {error && <p className="error">{error}</p>}
          {notice && <p className="notice">{notice}</p>}
          <button type="submit">Post job</button>
        </form>
      </section>

      <section>
        <h3>Your job postings</h3>
        {jobs.length === 0 && <p>No jobs posted yet.</p>}
        <ul className="job-list">
          {jobs.map((job) => (
            <li key={job.id} className="job-list-item">
              <Link to={`/recruiter/jobs/${job.id}`}>
                <strong>{job.title}</strong> — {job.location || "Remote"} ({job.status})
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
