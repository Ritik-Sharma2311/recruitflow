import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";
import LinkedInConnect from "../components/LinkedInConnect";
import LoadError from "../components/LoadError";
import Icon from "../components/Icon";
import PostJobDrawer from "../components/PostJobDrawer";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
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

function JobsTable({ jobs }) {
  const navigate = useNavigate();
  return (
    <div className="card table-card">
      <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Job</th>
              <th className="num">Applicants</th>
              <th>LinkedIn</th>
              <th>Status</th>
              <th>Posted</th>
              <th aria-label="Open" />
            </tr>
          </thead>
          <tbody>
            {jobs.map((job) => {
              const li = LINKEDIN_PILL[job.linkedin_status];
              return (
                <tr key={job.id} onClick={() => navigate(`/recruiter/jobs/${job.id}`)}>
                  <td>
                    <Link to={`/recruiter/jobs/${job.id}`} className="table-title" onClick={(e) => e.stopPropagation()}>
                      {job.title}
                    </Link>
                    <div className="muted small">
                      {job.location || "Remote"}{job.employment_type ? ` · ${job.employment_type}` : ""}
                    </div>
                  </td>
                  <td className="num">{job.application_count}</td>
                  <td>{li ? <span className={`pill ${li.cls}`}>{li.label}</span> : <span className="faint">—</span>}</td>
                  <td><span className={`pill pill-dot ${job.status === "open" ? "pill-success" : ""}`}>{job.status}</span></td>
                  <td className="muted nowrap">{timeAgo(job.created_at)}</td>
                  <td className="chev"><Icon name="chevronRight" size={16} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function SkeletonGrid() {
  return (
    <div className="card stack">
      {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 40 }} />)}
    </div>
  );
}

export default function RecruiterDashboard() {
  const { user } = useAuth();
  const [jobs, setJobs] = useState(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("newest");
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const handledLinkedInResult = useRef(false);

  // Back from LinkedIn's consent page: ?linkedin=connected | error&reason=...
  // (The ref stops a second toast when React runs effects twice in dev.)
  useEffect(() => {
    const result = params.get("linkedin");
    if (!result || handledLinkedInResult.current) return;
    handledLinkedInResult.current = true;
    if (result === "connected") toast.success("LinkedIn connected", "New jobs will be posted to your profile.");
    else if (params.get("reason") === "cancelled") toast.error("LinkedIn not connected", "You cancelled on LinkedIn.");
    else toast.error("LinkedIn connection failed", "Please try again.");
    setParams({}, { replace: true });
  }, [params, setParams, toast]);

  async function loadJobs() {
    try {
      const { data } = await api.get("/api/jobs/mine");
      setJobs(data);
      setFailed(false);
    } catch {
      setFailed(true);
    }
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
          <h1>{greeting()}{firstName ? `, ${firstName}` : ""}</h1>
          <p className="muted">An overview of your open roles and applicants.</p>
        </div>
        <button type="button" className="btn btn-primary btn-lg" onClick={() => setDrawerOpen(true)}>
          <Icon name="plus" size={18} /> Post a job
        </button>
      </div>

      <div className="grid grid-4" style={{ marginBottom: "2rem" }}>
        <StatCard icon="briefcase" tone="primary" value={stats.open} label="Open jobs" />
        <StatCard icon="users" tone="info" value={stats.applicants} label="Total applicants" />
        <StatCard icon="linkedin" tone="success" value={stats.linkedin} label="Live on LinkedIn" />
        <StatCard icon="trending" tone="warning" value={stats.avg} label="Applicants per job" />
      </div>

      <LinkedInConnect />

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

      {jobs === null && failed ? (
        <LoadError onRetry={loadJobs} />
      ) : jobs === null ? (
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
        <JobsTable jobs={visible} />
      )}

      <PostJobDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} onCreated={loadJobs} />
    </>
  );
}
