import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";
import Icon from "../components/Icon";
import PostJobDrawer from "../components/PostJobDrawer";
import { useAuth } from "../context/AuthContext";
import { greeting, timeAgo } from "../utils/format";

const LINKEDIN_PILL = {
  posted: { cls: "pill-linkedin", label: "On LinkedIn" },
  pending: { cls: "pill-warning", label: "Posting…" },
  failed: { cls: "pill-danger", label: "LinkedIn failed" },
};

function StatCard({ icon, tone, value, label }) {
  return (
    <div className={`card stat-card tone-${tone}`}>
      <div className="stat-icon"><Icon name={icon} size={20} /></div>
      <div>
        <div className="stat-value">{value}</div>
        <div className="stat-label">{label}</div>
      </div>
    </div>
  );
}

function JobCard({ job }) {
  const li = LINKEDIN_PILL[job.linkedin_status];
  return (
    <Link to={`/recruiter/jobs/${job.id}`} className="card job-card">
      <div className="row-between">
        <span className={`pill pill-dot ${job.status === "open" ? "pill-success" : ""}`}>{job.status}</span>
        {li && <span className={`pill ${li.cls}`}><Icon name="linkedin" size={12} /> {li.label}</span>}
      </div>
      <div>
        <h3>{job.title}</h3>
        <div className="meta-row" style={{ marginTop: "0.45rem" }}>
          <span><Icon name="pin" size={14} />{job.location || "Remote"}</span>
          {job.employment_type && <span><Icon name="briefcase" size={14} />{job.employment_type}</span>}
        </div>
      </div>
      <p className="desc">{job.description}</p>
      <div className="job-card-footer">
        <span className="row small" style={{ fontWeight: 650 }}>
          <Icon name="users" size={16} />
          {job.application_count} applicant{job.application_count === 1 ? "" : "s"}
        </span>
        <span className="faint small row"><Icon name="clock" size={13} />{timeAgo(job.created_at)}</span>
      </div>
    </Link>
  );
}

function SkeletonGrid() {
  return (
    <div className="grid grid-3">
      {[0, 1, 2].map((i) => (
        <div key={i} className="card stack">
          <div className="skeleton" style={{ height: 18, width: "40%" }} />
          <div className="skeleton" style={{ height: 22, width: "75%" }} />
          <div className="skeleton" style={{ height: 60 }} />
        </div>
      ))}
    </div>
  );
}

export default function RecruiterDashboard() {
  const { user } = useAuth();
  const [jobs, setJobs] = useState(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("newest");
  const [drawerOpen, setDrawerOpen] = useState(false);

  async function loadJobs() {
    const { data } = await api.get("/api/jobs/mine");
    setJobs(data);
  }

  useEffect(() => {
    loadJobs();
  }, []);

  // LinkedIn posts publish in the background; refresh once so "Posting…" settles.
  useEffect(() => {
    if (!jobs?.some((j) => j.linkedin_status === "pending")) return undefined;
    const timer = setTimeout(loadJobs, 2000);
    return () => clearTimeout(timer);
  }, [jobs]);

  const stats = useMemo(() => {
    const list = jobs || [];
    const applicants = list.reduce((sum, j) => sum + j.application_count, 0);
    return {
      open: list.filter((j) => j.status === "open").length,
      applicants,
      linkedin: list.filter((j) => j.linkedin_status === "posted").length,
      avg: list.length ? (applicants / list.length).toFixed(1) : "0",
    };
  }, [jobs]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = (jobs || []).filter((j) =>
      !q || [j.title, j.location, j.employment_type, j.description].some((v) => v?.toLowerCase().includes(q)));
    if (sort === "applicants") return [...list].sort((a, b) => b.application_count - a.application_count);
    return list;
  }, [jobs, query, sort]);

  const firstName = user?.full_name?.split(" ")[0];

  return (
    <>
      <div className="page-header">
        <div>
          <div className="eyebrow">{user?.company_name || "Recruiter"} · Dashboard</div>
          <h1>{greeting()}{firstName ? `, ${firstName}` : ""} 👋</h1>
          <p className="muted">Here's what's happening with your hiring today.</p>
        </div>
        <button type="button" className="btn btn-gradient btn-lg" onClick={() => setDrawerOpen(true)}>
          <Icon name="plus" size={18} /> Post a job
        </button>
      </div>

      <div className="grid grid-4" style={{ marginBottom: "2rem" }}>
        <StatCard icon="briefcase" tone="primary" value={stats.open} label="Open jobs" />
        <StatCard icon="users" tone="info" value={stats.applicants} label="Total applicants" />
        <StatCard icon="linkedin" tone="success" value={stats.linkedin} label="Live on LinkedIn" />
        <StatCard icon="trending" tone="warning" value={stats.avg} label="Applicants per job" />
      </div>

      <div className="row-between" style={{ marginBottom: "1rem" }}>
        <h2>Your jobs</h2>
      </div>

      {jobs && jobs.length > 0 && (
        <div className="toolbar">
          <div className="input-icon">
            <Icon name="search" size={16} />
            <input className="input" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search your jobs…" />
          </div>
          <div className="chips">
            <button type="button" className={`chip ${sort === "newest" ? "active" : ""}`} onClick={() => setSort("newest")}>Newest</button>
            <button type="button" className={`chip ${sort === "applicants" ? "active" : ""}`} onClick={() => setSort("applicants")}>Most applicants</button>
          </div>
        </div>
      )}

      {jobs === null ? (
        <SkeletonGrid />
      ) : jobs.length === 0 ? (
        <div className="card">
          <EmptyState
            icon="briefcase"
            title="Post your first job"
            action={<button type="button" className="btn btn-primary" onClick={() => setDrawerOpen(true)}><Icon name="plus" size={16} /> Post a job</button>}
          >
            Candidates can apply as soon as it's live, and it's shared on LinkedIn for you automatically.
          </EmptyState>
        </div>
      ) : visible.length === 0 ? (
        <div className="card"><EmptyState icon="search" title="No matching jobs">Try a different search.</EmptyState></div>
      ) : (
        <div className="grid grid-3">
          {visible.map((job) => <JobCard key={job.id} job={job} />)}
        </div>
      )}

      <PostJobDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} onCreated={loadJobs} />
    </>
  );
}
