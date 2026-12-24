import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";
import LoadError from "../components/LoadError";
import Icon from "../components/Icon";
import PublicShell from "../components/PublicShell";
import { timeAgo } from "../utils/format";

// Open positions, visible to anyone. There are no applicant accounts: "Apply"
// goes straight to the form.
export default function PublicJobs() {
  const [jobs, setJobs] = useState(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");

  useEffect(() => {
    api.get("/api/jobs").then(({ data }) => setJobs(data)).catch(() => setFailed(true));
  }, []);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (jobs || []).filter((j) => !q || [j.title, j.location, j.company_name, j.description].some((v) => v?.toLowerCase().includes(q)));
  }, [jobs, query]);

  return (
    <PublicShell>
      <div className="page-header">
        <div>
          <h1>Open positions</h1>
          <p className="muted">{jobs ? `${jobs.length} open position${jobs.length === 1 ? "" : "s"}. No account needed to apply.` : "Loading open positions"}</p>
        </div>
      </div>

      <div className="toolbar">
        <div className="input-icon">
          <Icon name="search" size={16} />
          <input className="input" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title, company, location or skill" aria-label="Search jobs" />
        </div>
      </div>

      {failed ? (
        <LoadError />
      ) : jobs === null ? (
        <div className="card stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 64 }} />)}</div>
      ) : visible.length === 0 ? (
        <div className="card">
          <EmptyState icon="briefcase" title={jobs.length ? "No jobs match your search" : "No open jobs yet"}>
            {jobs.length ? "Try a different keyword." : "Check back soon."}
          </EmptyState>
        </div>
      ) : (
        <div className="card list-card">
          {visible.map((job) => (
            <article key={job.id} className="job-row">
              <div className="job-row-main">
                <h3>{job.title}</h3>
                <div className="meta-row">
                  <span><Icon name="building" size={14} />{job.company_name || "Hiring company"}</span>
                  <span><Icon name="pin" size={14} />{job.location || "Remote"}</span>
                  {job.employment_type && <span><Icon name="briefcase" size={14} />{job.employment_type}</span>}
                  <span><Icon name="clock" size={14} />{timeAgo(job.created_at)}</span>
                </div>
                <p className="desc">{job.description}</p>
              </div>
              <div className="job-row-action">
                <Link to={`/apply/${job.id}`} className="btn btn-primary btn-sm">Apply</Link>
              </div>
            </article>
          ))}
        </div>
      )}
    </PublicShell>
  );
}
