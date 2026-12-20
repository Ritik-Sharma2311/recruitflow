import { useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import ApplyModal from "../components/ApplyModal";
import Avatar from "../components/Avatar";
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
      <section className="hero">
        <h1>Find your next role</h1>
        <p>{jobs ? `${jobs.length} open position${jobs.length === 1 ? "" : "s"}` : "Loading open positions"} from companies hiring now.</p>
        <div className="hero-search input-icon">
          <Icon name="search" size={18} />
          <input className="input" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by title, company, location or skill…" aria-label="Search jobs" />
        </div>
      </section>

      {types.length > 1 && (
        <div className="toolbar">
          <div className="chips">
            {types.map((t) => (
              <button key={t} type="button" className={`chip ${type === t ? "active" : ""}`} onClick={() => setType(t)}>{t}</button>
            ))}
          </div>
          <span className="spacer" />
          <span className="muted small">{visible.length} result{visible.length === 1 ? "" : "s"}</span>
        </div>
      )}

      {jobs === null ? (
        <div className="grid grid-3">
          {[0, 1, 2].map((i) => <div key={i} className="card"><div className="skeleton" style={{ height: 170 }} /></div>)}
        </div>
      ) : visible.length === 0 ? (
        <div className="card">
          <EmptyState icon={jobs.length ? "search" : "briefcase"} title={jobs.length ? "No jobs match your search" : "No open jobs yet"}>
            {jobs.length ? "Try a different keyword or filter." : "Check back soon. New roles are posted all the time."}
          </EmptyState>
        </div>
      ) : (
        <div className="grid grid-3">
          {visible.map((job) => {
            const applied = appliedIds.has(job.id);
            return (
              <article key={job.id} className="card job-card" style={{ cursor: "default" }}>
                <div className="row" style={{ gap: "0.75rem" }}>
                  <Avatar name={job.company_name || job.title} square />
                  <div style={{ minWidth: 0 }}>
                    <h3>{job.title}</h3>
                    <div className="muted small">{job.company_name || "Hiring company"}</div>
                  </div>
                </div>
                <div className="meta-row">
                  <span><Icon name="pin" size={14} />{job.location || "Remote"}</span>
                  {job.employment_type && <span><Icon name="briefcase" size={14} />{job.employment_type}</span>}
                </div>
                <p className="desc">{job.description}</p>
                <div className="job-card-footer">
                  <span className="faint small row"><Icon name="clock" size={13} />{timeAgo(job.created_at)}</span>
                  {applied ? (
                    <span className="pill pill-success"><Icon name="check" size={13} /> Applied</span>
                  ) : (
                    <button type="button" className="btn btn-primary btn-sm" onClick={() => setApplyingTo(job)}>
                      Apply now <Icon name="arrowRight" size={14} />
                    </button>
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
