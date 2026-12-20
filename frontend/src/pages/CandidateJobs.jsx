import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import ApplyModal from "../components/ApplyModal";
import EmptyState from "../components/EmptyState";
import Icon from "../components/Icon";
import { timeAgo } from "../utils/format";

export default function CandidateJobs() {
  const [jobs, setJobs] = useState(null);
  const [appliedIds, setAppliedIds] = useState(new Set());
  const [query, setQuery] = useState("");
  const [type, setType] = useState("All");
  const [applyingTo, setApplyingTo] = useState(null);

  useEffect(() => {
    api.get("/api/jobs").then(({ data }) => setJobs(data));
    api.get("/api/applications/me").then(({ data }) => setAppliedIds(new Set(data.map((a) => a.job_id))));
  }, []);

  // Group employment types case-insensitively ("Full-time" == "full-time"),
  // showing the first spelling seen.
  const types = useMemo(() => {
    const byKey = new Map();
    (jobs || []).forEach((j) => {
      const t = j.employment_type?.trim();
      if (t && !byKey.has(t.toLowerCase())) byKey.set(t.toLowerCase(), t);
    });
    return ["All", ...byKey.values()];
  }, [jobs]);

  const visible = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (jobs || []).filter((j) => {
      if (type !== "All" && j.employment_type?.trim().toLowerCase() !== type.toLowerCase()) return false;
      return !q || [j.title, j.location, j.company_name, j.description].some((v) => v?.toLowerCase().includes(q));
    });
  }, [jobs, query, type]);

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Open positions</h1>
          <p className="muted">{jobs ? `${jobs.length} open position${jobs.length === 1 ? "" : "s"}` : "Loading open positions"}</p>
        </div>
      </div>

      <div className="toolbar">
        <div className="input-icon">
          <Icon name="search" size={16} />
          <input className="input" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title, company, location or skill" aria-label="Search jobs" />
        </div>
        {types.length > 1 && (
          <div className="chips">
            {types.map((t) => (
              <button key={t} type="button" className={`chip ${type === t ? "active" : ""}`} onClick={() => setType(t)}>{t}</button>
            ))}
          </div>
        )}
        <span className="spacer" />
        <span className="muted small">{visible.length} result{visible.length === 1 ? "" : "s"}</span>
      </div>

      {jobs === null ? (
        <div className="card stack">
          {[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 64 }} />)}
        </div>
      ) : visible.length === 0 ? (
        <div className="card">
          <EmptyState icon={jobs.length ? "search" : "briefcase"} title={jobs.length ? "No jobs match your search" : "No open jobs yet"}>
            {jobs.length ? "Try a different keyword or filter." : "Check back soon. New roles are posted all the time."}
          </EmptyState>
        </div>
      ) : (
        <div className="card list-card">
          {visible.map((job) => {
            const applied = appliedIds.has(job.id);
            return (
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
                  {applied ? (
                    <span className="pill pill-success"><Icon name="check" size={13} /> Applied</span>
                  ) : (
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => setApplyingTo(job)}>Apply</button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      <ApplyModal
        job={applyingTo}
        onClose={() => setApplyingTo(null)}
        onApplied={(id) => setAppliedIds((s) => new Set([...s, id]))}
      />
    </>
  );
}
