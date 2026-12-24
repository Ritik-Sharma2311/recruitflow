import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { downloadCv } from "../api/downloadCv";
import Avatar from "../components/Avatar";
import EmptyState from "../components/EmptyState";
import Icon from "../components/Icon";
import LinkedInPostCard from "../components/LinkedInPostCard";
import LoadError from "../components/LoadError";
import ApplicantProfile from "../components/ApplicantProfile";
import ScanBadge, { cvBlockedReason, isCvReady } from "../components/ScanBadge";
import SourceBadge from "../components/SourceBadge";
import Sheet from "../components/Sheet";
import { useToast } from "../context/ToastContext";
import { errorMessage, stageColor, timeAgo } from "../utils/format";
import { usePollWhilePending } from "../utils/scan";
import LinkedInComments from "../components/LinkedInComments";

function CandidateCard({ app, stages, onMove, onOpen, onDownload, dragging, setDragging }) {
  return (
    <div
      className={`cand-card ${dragging === app.id ? "dragging" : ""}`}
      draggable
      onDragStart={(e) => {
        e.dataTransfer.setData("text/plain", app.id);
        e.dataTransfer.effectAllowed = "move";
        setDragging(app.id);
      }}
      onDragEnd={() => setDragging(null)}
      onClick={() => onOpen(app)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => e.key === "Enter" && onOpen(app)}
    >
      <div className="row">
        <Avatar name={app.candidate_name} seed={app.candidate_email} size="sm" />
        <div style={{ minWidth: 0 }}>
          <div className="name">{app.candidate_name || "Candidate"}</div>
          <div className="email">{app.candidate_email || "No email"}</div>
        </div>
      </div>
      {app.source !== "website" && <div style={{ marginTop: "0.4rem" }}><SourceBadge source={app.source} demo={app.is_demo} /></div>}
      <div className="cand-card-actions" onClick={(e) => e.stopPropagation()}>
        <select
          className="select"
          value={app.current_stage_id || ""}
          onChange={(e) => onMove(app, e.target.value)}
          aria-label={`Move ${app.candidate_name}`}
        >
          {stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
        <div className="row" style={{ gap: "0.25rem" }}>
          <span className="faint small" title={new Date(app.created_at).toLocaleString()}>{timeAgo(app.created_at).replace(" ago", "")}</span>
          <ScanBadge status={app.cv_scan_status} />
          <button
            type="button"
            className="btn btn-ghost btn-icon btn-sm"
            onClick={() => onDownload(app)}
            disabled={!isCvReady(app)}
            title={isCvReady(app) ? "Download CV" : cvBlockedReason(app)}
            aria-label="Download CV"
          >
            <Icon name="download" size={15} />
          </button>
        </div>
      </div>
    </div>
  );
}

export default function JobDetail() {
  const { jobId } = useParams();
  const [job, setJob] = useState(null);
  const [applications, setApplications] = useState([]);
  const [stages, setStages] = useState([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [dragging, setDragging] = useState(null);
  const [dropTarget, setDropTarget] = useState(null);
  const [selected, setSelected] = useState(null);
  const toast = useToast();

  useEffect(() => {
    async function load() {
      const [jobRes, appsRes, stagesRes] = await Promise.all([
        api.get(`/api/jobs/${jobId}`),
        api.get(`/api/applications/job/${jobId}`),
        api.get(`/api/applications/job/${jobId}/stages`),
      ]);
      setJob(jobRes.data);
      setApplications(appsRes.data);
      setStages(stagesRes.data);
      setLoading(false);
    }
    load().catch((err) => {
      setFailed(err.response?.status !== 404);
      setLoading(false);
    });
  }, [jobId]);

  const reloadApplications = useCallback(async () => {
    const { data } = await api.get(`/api/applications/job/${jobId}`);
    setApplications(data);
    setSelected((current) => (current ? data.find((a) => a.id === current.id) || current : current));
  }, [jobId]);
  usePollWhilePending(applications, reloadApplications);

  const byStage = useMemo(() => {
    const groups = Object.fromEntries(stages.map((s) => [s.id, []]));
    applications.forEach((a) => groups[a.current_stage_id]?.push(a));
    return groups;
  }, [applications, stages]);

  const stageName = (id) => stages.find((s) => s.id === id)?.name;

  // Optimistic move: update the board first, roll back if the API refuses.
  async function moveStage(app, stageId) {
    if (!stageId || app.current_stage_id === stageId) return;
    const name = stageName(stageId);
    const moved = { ...app, current_stage_id: stageId, current_stage_name: name };
    setApplications((list) => list.map((a) => (a.id === app.id ? moved : a)));
    if (selected?.id === app.id) setSelected(moved);
    try {
      await api.patch(`/api/applications/${app.id}/stage`, { stage_id: stageId });
      toast.success(`Moved to ${name}`, app.candidate_name);
    } catch (err) {
      // put back only this applicant: other moves may have succeeded meanwhile
      setApplications((list) => list.map((a) => (a.id === app.id ? app : a)));
      if (selected?.id === app.id) setSelected(app);
      toast.error("Couldn't move candidate", errorMessage(err));
    }
  }

  async function handleDownload(app) {
    try {
      await downloadCv(app.id);
    } catch {
      toast.error("Couldn't download the CV", "Please try again.");
    }
  }

  async function remove(app) {
    try {
      await api.delete(`/api/applications/${app.id}`);
      setSelected(null);
      setApplications((list) => list.filter((a) => a.id !== app.id));
      toast.success("Applicant deleted", app.candidate_name);
    } catch (err) {
      toast.error("Couldn't delete", errorMessage(err));
    }
  }

  async function toggleStatus() {
    const next = job.status === "open" ? "closed" : "open";
    if (next === "closed" && !window.confirm("Close this job? Nobody will be able to apply until you reopen it.")) return;
    try {
      const { data } = await api.patch(`/api/jobs/${job.id}`, { status: next });
      setJob(data);
      toast.success(next === "closed" ? "Job closed" : "Job reopened");
    } catch (err) {
      toast.error("Couldn't update the job", errorMessage(err));
    }
  }

  function onDrop(e, stageId) {
    e.preventDefault();
    setDropTarget(null);
    const app = applications.find((a) => a.id === e.dataTransfer.getData("text/plain"));
    if (app) moveStage(app, stageId);
  }

  if (loading) {
    return (
      <div className="stack">
        <div className="skeleton" style={{ height: 28, width: 280 }} />
        <div className="skeleton" style={{ height: 18, width: 380 }} />
        <div className="row" style={{ gap: "0.9rem", marginTop: "1.5rem" }}>
          {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton" style={{ height: 260, flex: "0 0 260px" }} />)}
        </div>
      </div>
    );
  }
  if (failed) return <LoadError />;
  if (!job) return <EmptyState icon="alert" title="Job not found">It may have been removed.</EmptyState>;

  const total = applications.length;
  const countIn = (name) => applications.filter((a) => a.current_stage_name?.toLowerCase() === name).length;

  return (
    <>
      <Link to="/recruiter" className="back-link"><Icon name="arrowLeft" size={16} /> All jobs</Link>

      <div className="page-header">
        <div>
          <div className="row wrap" style={{ marginBottom: "0.5rem" }}>
            <span className={`pill pill-dot ${job.status === "open" ? "pill-success" : ""}`}>{job.status}</span>
            <span className="faint small">Posted {timeAgo(job.created_at)}</span>
          </div>
          <h1>{job.title}</h1>
          <div className="meta-row" style={{ marginTop: "0.5rem" }}>
            <span><Icon name="pin" size={15} />{job.location || "Remote"}</span>
            {job.employment_type && <span><Icon name="briefcase" size={15} />{job.employment_type}</span>}
            <span><Icon name="users" size={15} />{total} applicant{total === 1 ? "" : "s"}</span>
          </div>
        </div>
        <div className="row">
          <button type="button" className="btn btn-secondary btn-sm" onClick={toggleStatus}>
            {job.status === "open" ? "Close job" : "Reopen job"}
          </button>
          <div className="card" style={{ padding: "0.7rem 1.1rem", textAlign: "center" }}>
            <div className="stat-value" style={{ fontSize: "1.4rem" }}>{countIn("interview")}</div>
            <div className="stat-label">Interviewing</div>
          </div>
          <div className="card" style={{ padding: "0.7rem 1.1rem", textAlign: "center" }}>
            <div className="stat-value" style={{ fontSize: "1.4rem", color: "var(--success)" }}>{countIn("hired")}</div>
            <div className="stat-label">Hired</div>
          </div>
        </div>
      </div>

      <div className="card" style={{ marginBottom: "1.5rem" }}>
        <div className="card-header">
          <div className="card-title">
            <Icon name="kanban" />
            <h3>Hiring pipeline</h3>
          </div>
          <span className="muted small">Drag candidates between stages</span>
        </div>

        {total === 0 ? (
          <EmptyState icon="users" title="No applicants yet">
            Applicants from the website, email and LinkedIn comments appear here in the first stage. Share the apply link or sync your LinkedIn comments.
          </EmptyState>
        ) : (
          <div className="kanban">
            {stages.map((stage) => (
              <div
                key={stage.id}
                className={`kanban-col ${dropTarget === stage.id ? "drop-target" : ""}`}
                style={{ "--stage-color": stageColor(stage.name) }}
                onDragOver={(e) => { e.preventDefault(); setDropTarget(stage.id); }}
                onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setDropTarget(null); }}
                onDrop={(e) => onDrop(e, stage.id)}
              >
                <div className="kanban-col-header">
                  <h4>{stage.name}</h4>
                  <span className="kanban-count">{byStage[stage.id]?.length || 0}</span>
                </div>
                {byStage[stage.id]?.length ? (
                  byStage[stage.id].map((app) => (
                    <CandidateCard
                      key={app.id}
                      app={app}
                      stages={stages}
                      onMove={moveStage}
                      onOpen={setSelected}
                      onDownload={handleDownload}
                      dragging={dragging}
                      setDragging={setDragging}
                    />
                  ))
                ) : (
                  <div className="kanban-empty">Drop a candidate here</div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-header">
            <div className="card-title"><Icon name="trending" /><h3>Pipeline funnel</h3></div>
            <span className="muted small">{total} total</span>
          </div>
          <div className="funnel">
            {stages.map((s) => {
              const count = byStage[s.id]?.length || 0;
              const pct = total ? Math.round((count / total) * 100) : 0;
              return (
                <div key={s.id} className="funnel-row" style={{ "--stage-color": stageColor(s.name) }}>
                  <span className="muted">{s.name}</span>
                  <div className="funnel-track"><div className="funnel-bar" style={{ width: `${pct}%` }} /></div>
                  <span className="funnel-num">{count} <span className="faint small">· {pct}%</span></span>
                </div>
              );
            })}
          </div>
          <div style={{ marginTop: "1.25rem", paddingTop: "1rem", borderTop: "1px dashed var(--border)" }}>
            <h3 style={{ marginBottom: "0.5rem" }}>About the role</h3>
            <p className="muted small" style={{ whiteSpace: "pre-wrap" }}>{job.description}</p>
          </div>
        </div>

        <div className="stack" style={{ gap: "1.1rem" }}>
          <LinkedInPostCard jobId={jobId} />
          <LinkedInComments jobId={jobId} onImported={reloadApplications} />
        </div>
      </div>

      <Sheet
        open={!!selected}
        onClose={() => setSelected(null)}
        variant="drawer"
        title={selected?.candidate_name || "Candidate"}
        subtitle={`Applied ${timeAgo(selected?.created_at)} for ${job.title}`}
      >
        {selected && (
          <div className="stack" style={{ gap: "1.25rem" }}>
            <div className="row" style={{ gap: "0.9rem" }}>
              <Avatar name={selected.candidate_name} seed={selected.candidate_email || selected.id} size="lg" />
              <div>
                <div style={{ fontWeight: 700, fontSize: "1.05rem" }}>{selected.candidate_name}</div>
                <div className="muted small">{selected.current_company || selected.location || "Applicant"}</div>
              </div>
            </div>

            <div>
              <div className="field-label" style={{ marginBottom: "0.5rem" }}>Stage</div>
              <div className="chips">
                {stages.map((s) => (
                  <button key={s.id} type="button"
                    className={`chip ${selected.current_stage_id === s.id ? "active" : ""}`}
                    style={selected.current_stage_id === s.id ? { background: stageColor(s.name), borderColor: stageColor(s.name) } : undefined}
                    onClick={() => moveStage(selected, s.id)}>
                    {s.name}
                  </button>
                ))}
              </div>
            </div>

            <ApplicantProfile app={{ ...selected, job_title: job.title }} onDownload={handleDownload} onDelete={remove} />
          </div>
        )}
      </Sheet>
    </>
  );
}
