import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { downloadCv } from "../api/downloadCv";
import ApplicantProfile from "../components/ApplicantProfile";
import Avatar from "../components/Avatar";
import EmptyState from "../components/EmptyState";
import Icon from "../components/Icon";
import LoadError from "../components/LoadError";
import ScanBadge from "../components/ScanBadge";
import Sheet from "../components/Sheet";
import SourceBadge from "../components/SourceBadge";
import { useToast } from "../context/ToastContext";
import { errorMessage, timeAgo } from "../utils/format";
import { usePollWhilePending } from "../utils/scan";
import { SOURCE_FILTERS } from "../utils/source";

// Every applicant from every source in one list: the website form, the hiring
// mailbox, and LinkedIn comments.
const PAGE_SIZE = 100;

export default function Inbox() {
  const [items, setItems] = useState(null);
  const [failed, setFailed] = useState(false);
  const [unassigned, setUnassigned] = useState(0);
  const latest = useRef(0);
  const [jobs, setJobs] = useState([]);
  const [status, setStatus] = useState(null);
  const [source, setSource] = useState("");
  const [onlyUnassigned, setOnlyUnassigned] = useState(false);
  const [selected, setSelected] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const [limit, setLimit] = useState(PAGE_SIZE);
  const toast = useToast();

  const load = useCallback(async () => {
    const params = { limit };
    if (source) params.source = source;
    if (onlyUnassigned) params.unassigned = true;
    const request = ++latest.current;
    const [{ data }, { data: count }] = await Promise.all([
      api.get("/api/inbox", { params }),
      api.get("/api/inbox/unassigned-count"),
    ]);
    if (request !== latest.current) return; // a newer filter was chosen meanwhile
    setFailed(false);
    setUnassigned(count.count);
    setItems(data);
    setSelected((cur) => (cur ? data.find((a) => a.id === cur.id) || cur : cur));
  }, [source, onlyUnassigned, limit]);

  useEffect(() => { load().catch(() => setFailed(true)); }, [load]);
  useEffect(() => {
    api.get("/api/jobs/mine").then(({ data }) => setJobs(data)).catch(() => {});
    api.get("/api/inbox/status").then(({ data }) => setStatus(data)).catch(() => {});
  }, []);
  usePollWhilePending(items, load);

  async function checkMailbox() {
    setSyncing(true);
    try {
      const { data } = await api.post("/api/inbox/sync", null, { timeout: 0 }); // scanning many CVs can be slow
      const parts = [];
      if (data.created) parts.push(`${data.created} new applicant${data.created === 1 ? "" : "s"}`);
      if (data.updated) parts.push(`${data.updated} CV${data.updated === 1 ? "" : "s"} added`);
      toast.success("Mailbox checked", parts.join(", ") || "No new applicants");
      await load();
      api.get("/api/inbox/status").then(({ data: s }) => setStatus(s)).catch(() => {});
    } catch (err) {
      toast.error("Couldn't check the mailbox", errorMessage(err));
    } finally {
      setSyncing(false);
    }
  }

  async function assign(app, jobId) {
    if (!jobId) return;
    try {
      await api.patch(`/api/applications/${app.id}/assign`, { job_id: jobId });
      toast.success("Filed under the job", app.candidate_name);
      await load();
    } catch (err) {
      toast.error("Couldn't file this applicant", errorMessage(err));
    }
  }

  async function remove(app) {
    try {
      await api.delete(`/api/applications/${app.id}`);
      setSelected(null);
      toast.success("Applicant deleted", app.candidate_name);
      await load();
    } catch (err) {
      toast.error("Couldn't delete", errorMessage(err));
    }
  }

  async function handleDownload(app) {
    try { await downloadCv(app.id); } catch { toast.error("Couldn't download the CV", "Please try again."); }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h1>Inbox</h1>
          <p className="muted">Everyone who applied or showed interest, from the website, email and LinkedIn, in one place.</p>
        </div>
        <button type="button" className="btn btn-primary" onClick={checkMailbox} disabled={syncing || status?.mailbox_configured === false}
          title={status?.mailbox_configured === false && !status.owned_by_other ? "Add GMAIL_ADDRESS and GMAIL_APP_PASSWORD to turn this on" : undefined}>
          {syncing ? <span className="spinner" /> : <Icon name="refresh" size={16} />} Check mailbox
        </button>
      </div>

      {status && (
        <div className={`alert ${status.mailbox_configured ? "alert-info" : "alert-warning"}`} style={{ marginBottom: "1.25rem" }}>
          <Icon name="mail" size={18} />
          <span>
            {status.mailbox_configured
              ? <>Watching <strong>{status.mailbox}</strong>{status.auto_check_seconds ? ` every ${status.auto_check_seconds}s` : ""}. Emails sent there appear here as “Email” applicants.
                {status.last_error && <> Last check failed: {status.last_error}</>}</>
              : status.owned_by_other
                ? <>The hiring mailbox belongs to another account on this server.</>
                : <>The hiring mailbox isn't connected yet. Add a Gmail address and app password to <code>backend/.env</code> to pick up emailed CVs automatically.</>}
          </span>
        </div>
      )}

      <div className="toolbar">
        <div className="chips">
          {SOURCE_FILTERS.map((f) => (
            <button key={f.value} type="button" className={`chip ${source === f.value ? "active" : ""}`} onClick={() => setSource(f.value)}>{f.label}</button>
          ))}
        </div>
        <label className="row small" style={{ gap: "0.4rem" }}>
          <input type="checkbox" checked={onlyUnassigned} onChange={(e) => setOnlyUnassigned(e.target.checked)} />
          Not filed under a job{unassigned ? ` (${unassigned})` : ""}
        </label>
        <span className="spacer" />
        <span className="muted small">{items?.length || 0} applicant{items?.length === 1 ? "" : "s"}</span>
      </div>

      {failed ? (
        <LoadError onRetry={() => load().catch(() => setFailed(true))} />
      ) : items === null ? (
        <div className="card stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 56 }} />)}</div>
      ) : items.length === 0 ? (
        <div className="card">
          <EmptyState icon="inbox" title="Nothing here yet">
            Applicants appear as soon as they use the apply form, email the hiring address, or comment on your LinkedIn post.
          </EmptyState>
        </div>
      ) : (
        <div className="card table-card">
          <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr><th>Applicant</th><th>Source</th><th>Job</th><th>Contact</th><th>CV</th><th>Received</th></tr>
              </thead>
              <tbody>
                {items.map((a) => (
                  <tr key={a.id} onClick={() => setSelected(a)}>
                    <td>
                      <div className="row">
                        <Avatar name={a.candidate_name} seed={a.candidate_email || a.id} size="sm" />
                        <div style={{ minWidth: 0 }}>
                          <div className="table-title">{a.candidate_name}</div>
                          <div className="muted small">{a.candidate_email || "No email"}</div>
                        </div>
                      </div>
                    </td>
                    <td><SourceBadge source={a.source} demo={a.is_demo} /></td>
                    <td onClick={(e) => e.stopPropagation()}>
                      {a.job_id ? (
                        <span>{a.job_title}<div className="faint small">{a.current_stage_name}</div></span>
                      ) : (
                        <select className="select" value="" onChange={(e) => assign(a, e.target.value)} aria-label={`File ${a.candidate_name} under a job`}>
                          <option value="">File under a job…</option>
                          {jobs.map((j) => <option key={j.id} value={j.id}>{j.title}</option>)}
                        </select>
                      )}
                    </td>
                    <td className="small">
                      {a.applicant_phone || <span className="faint">—</span>}
                      {a.linkedin_url && <div><Icon name="linkedin" size={12} /> profile</div>}
                    </td>
                    <td onClick={(e) => e.stopPropagation()}>
                      {a.has_cv ? (
                        <span className="row" style={{ gap: "0.25rem" }}>
                          <ScanBadge status={a.cv_scan_status} />
                          <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => handleDownload(a)}
                            disabled={a.cv_scan_status !== "clean"} aria-label="Download CV"><Icon name="download" size={15} /></button>
                        </span>
                      ) : <ScanBadge status={a.cv_scan_status === "none" ? "none" : a.cv_scan_status} />}
                    </td>
                    <td className="muted small" title={new Date(a.created_at).toLocaleString()}>{timeAgo(a.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {items.length >= limit && (
            <div style={{ padding: "0.8rem", textAlign: "center" }}>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => setLimit(limit + PAGE_SIZE)}>Load more</button>
            </div>
          )}
        </div>
      )}

      <Sheet open={!!selected} onClose={() => setSelected(null)} variant="drawer"
        title={selected?.candidate_name || "Applicant"}
        subtitle={selected && `${timeAgo(selected.created_at)}${selected.job_title ? ` · ${selected.job_title}` : " · not filed under a job yet"}`}>
        {selected && <ApplicantProfile app={selected} onDownload={handleDownload} onDelete={remove} />}
      </Sheet>
    </>
  );
}
