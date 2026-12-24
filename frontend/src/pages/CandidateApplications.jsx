import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { downloadCv } from "../api/downloadCv";
import EmptyState from "../components/EmptyState";
import Icon from "../components/Icon";
import ScanBadge, { cvBlockedReason, isCvReady } from "../components/ScanBadge";
import { useToast } from "../context/ToastContext";
import { stageColor, timeAgo } from "../utils/format";
import { usePollWhilePending } from "../utils/scan";

// Progress tracker across a job's stages. "Rejected" isn't a step on the way
// to "Hired", so it's shown as a separate message instead.
function Stepper({ stages, current }) {
  const steps = stages.filter((s) => s.name.toLowerCase() !== "rejected");
  const index = steps.findIndex((s) => s.id === current);
  return (
    <div className="stepper">
      {steps.map((s, i) => {
        const state = i < index ? "done" : i === index ? "current" : "";
        return (
          <div key={s.id} className={`step ${state}`}>
            <span className="step-dot">{i < index ? <Icon name="check" size={14} strokeWidth={3} /> : i + 1}</span>
            {s.name}
          </div>
        );
      })}
    </div>
  );
}

export default function CandidateApplications() {
  const [applications, setApplications] = useState(null);
  const [stagesByJob, setStagesByJob] = useState({});
  const toast = useToast();

  useEffect(() => {
    async function load() {
      const { data } = await api.get("/api/applications/me");
      setApplications(data);
      const jobIds = [...new Set(data.map((a) => a.job_id))];
      const results = await Promise.all(jobIds.map((id) => api.get(`/api/applications/job/${id}/stages`)));
      setStagesByJob(Object.fromEntries(jobIds.map((id, i) => [id, results[i].data])));
    }
    load();
  }, []);

  const reloadApplications = useCallback(async () => {
    const { data } = await api.get("/api/applications/me");
    setApplications(data);
  }, []);
  usePollWhilePending(applications, reloadApplications);

  async function handleDownload(id) {
    try {
      await downloadCv(id);
    } catch {
      toast.error("Couldn't download your CV", "Please try again.");
    }
  }

  const active = (applications || []).filter((a) => !["rejected", "hired"].includes(a.current_stage_name?.toLowerCase())).length;

  return (
    <>
      <div className="page-header">
        <div>
          <div className="eyebrow">Your job search</div>
          <h1>My applications</h1>
          <p className="muted">
            {applications ? `${applications.length} application${applications.length === 1 ? "" : "s"} · ${active} in progress` : "Loading…"}
          </p>
        </div>
        <Link to="/jobs" className="btn btn-secondary"><Icon name="search" size={16} /> Find more jobs</Link>
      </div>

      {applications === null ? (
        <div className="stack">
          {[0, 1].map((i) => <div key={i} className="card"><div className="skeleton" style={{ height: 120 }} /></div>)}
        </div>
      ) : applications.length === 0 ? (
        <div className="card">
          <EmptyState icon="file" title="No applications yet" action={<Link to="/jobs" className="btn btn-primary">Browse open jobs</Link>}>
            When you apply for a job, you can follow its progress here, stage by stage.
          </EmptyState>
        </div>
      ) : (
        <div className="stack" style={{ gap: "1rem" }}>
          {applications.map((app) => {
            const stage = app.current_stage_name || "Applied";
            const lower = stage.toLowerCase();
            const stages = stagesByJob[app.job_id];
            return (
              <article key={app.id} className="card">
                <div className="row-between wrap">
                  <div>
                    <h3>{app.job_title || "Job"}</h3>
                    <div className="meta-row" style={{ marginTop: "0.35rem" }}>
                      <span><Icon name="calendar" size={14} />Applied {timeAgo(app.created_at)}</span>
                    </div>
                  </div>
                  <div className="row">
                    <span className="pill pill-dot" style={{ background: `${stageColor(stage)}1f`, color: stageColor(stage) }}>{stage}</span>
                    <ScanBadge status={app.cv_scan_status} />
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleDownload(app.id)}
                      disabled={!isCvReady(app)}
                      title={isCvReady(app) ? undefined : cvBlockedReason(app)}
                    >
                      <Icon name="download" size={14} /> My CV
                    </button>
                  </div>
                </div>

                {lower === "rejected" ? (
                  <div className="alert alert-warning" style={{ marginTop: "1rem" }}>
                    <Icon name="message" size={18} />
                    <span>The team decided not to move forward this time. Thank you for your interest.</span>
                  </div>
                ) : lower === "hired" ? (
                  <div className="security-note" style={{ marginTop: "1rem" }}>
                    <Icon name="sparkles" size={18} />
                    <span>Congratulations, you got the job.</span>
                  </div>
                ) : null}

                {stages && lower !== "rejected" && <div style={{ marginTop: "1.1rem" }}><Stepper stages={stages} current={app.current_stage_id} /></div>}

                {app.cover_note && (
                  <details style={{ marginTop: "0.9rem" }}>
                    <summary className="muted small" style={{ cursor: "pointer", fontWeight: 600 }}>Your cover note</summary>
                    <p className="small" style={{ whiteSpace: "pre-wrap", marginTop: "0.5rem" }}>{app.cover_note}</p>
                  </details>
                )}
              </article>
            );
          })}
        </div>
      )}
    </>
  );
}
