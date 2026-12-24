import { useEffect, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import EmptyState from "../components/EmptyState";
import LoadError from "../components/LoadError";
import Icon from "../components/Icon";
import PublicShell from "../components/PublicShell";
import { useToast } from "../context/ToastContext";
import { errorMessage, formatBytes } from "../utils/format";

const ALLOWED = ["pdf", "doc", "docx"];
const MAX_BYTES = 5 * 1024 * 1024;

function checkFile(file) {
  const ext = file.name.split(".").pop()?.toLowerCase();
  if (!ALLOWED.includes(ext)) return "Please upload a PDF or Word document (.pdf, .doc, .docx).";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_BYTES) return `That file is ${formatBytes(file.size)}. The limit is 5 MB.`;
  return null;
}

const EMPTY = {
  full_name: "", email: "", phone: "", linkedin_url: "", current_company: "",
  experience_years: "", location: "", notice_period: "", cover_note: "", website: "",
};

// The public application form. No account: the applicant fills this in and the
// recruiter sees everything in their inbox. A CV is optional (without one the
// LinkedIn link and the other details are what the recruiter works from).
export default function ApplyPage() {
  const { jobId } = useParams();
  const [params, setParams] = useSearchParams();
  const [job, setJob] = useState(undefined);
  // Restores what was typed before leaving for LinkedIn.
  const draftKey = `apply-draft:${jobId}`;
  const [form, setForm] = useState(() => ({ ...EMPTY, ...JSON.parse(sessionStorage.getItem(draftKey) || "{}") }));
  const [failed, setFailed] = useState(false);
  const cameBack = useRef(false);
  const [file, setFile] = useState(null);
  const [linkedinToken, setLinkedinToken] = useState(null);
  const [emailConfirmed, setEmailConfirmed] = useState(false);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [done, setDone] = useState(false);
  const inputRef = useRef(null);
  const toast = useToast();

  useEffect(() => {
    api.get(`/api/public/jobs/${jobId}`).then(({ data }) => setJob(data)).catch((err) => (err.response?.status === 404 || err.response?.status === 422 ? setJob(null) : setFailed(true)));
  }, [jobId]);

  // Back from "Apply with LinkedIn": prefill the name and email LinkedIn confirmed.
  useEffect(() => {
    const token = params.get("li");
    const result = params.get("linkedin");
    if ((!token && !result) || cameBack.current) return;
    cameBack.current = true;
    sessionStorage.removeItem(draftKey);
    setParams({}, { replace: true }); // keep the signed note out of the address bar and history
    if (result === "cancelled") toast.info("LinkedIn sign-in cancelled", "You can still fill in the form.");
    if (result === "failed") toast.error("LinkedIn sign-in failed", "You can still fill in the form.");
    if (!token) return;
    api.get("/api/public/linkedin/profile", { params: { token } })
      .then(({ data }) => {
        setLinkedinToken(token);
        setEmailConfirmed(!!data.email);
        setForm((f) => ({ ...f, full_name: data.name || f.full_name, email: data.email || f.email }));
      })
      .catch(() => toast.error("LinkedIn sign-in expired", "Please try again or fill in the form."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  function pick(f) {
    if (!f) return;
    const problem = checkFile(f);
    setError(problem ? { text: problem } : null);
    setFile(problem ? null : f);
  }

  async function applyWithLinkedIn() {
    try {
      const { data } = await api.get("/api/public/linkedin/start", { params: { job_id: jobId }, withCredentials: true });
      sessionStorage.setItem(draftKey, JSON.stringify(form));
      window.location.href = data.url;
    } catch (err) {
      toast.error("Apply with LinkedIn isn't available", errorMessage(err));
    }
  }

  async function submit(e) {
    e.preventDefault();
    setError(null);
    const data = new FormData();
    Object.entries(form).forEach(([k, v]) => { if (v !== "") data.append(k, v); });
    if (linkedinToken) data.append("linkedin_token", linkedinToken);
    if (file) data.append("cv", file);

    setSubmitting(true);
    try {
      await api.post(`/api/public/jobs/${jobId}/apply`, data, { headers: { "Content-Type": "multipart/form-data" } });
      setDone(true);
    } catch (err) {
      const status = err.response?.status;
      const text = status === 429 ? "Too many applications from this connection. Please try again later." : errorMessage(err, "Could not submit your application.");
      setError({ text, security: /malware|signature|scan|spoofed|not a valid|not a word/i.test(text) });
    } finally {
      setSubmitting(false);
    }
  }

  if (failed) return <PublicShell><LoadError /></PublicShell>;
  if (job === undefined) {
    return <PublicShell><div className="card stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" style={{ height: 48 }} />)}</div></PublicShell>;
  }
  if (job === null) {
    return (
      <PublicShell>
        <div className="card">
          <EmptyState icon="alert" title="This job isn't open for applications">
            It may have been filled or removed. <Link to="/jobs">See open positions</Link>.
          </EmptyState>
        </div>
      </PublicShell>
    );
  }
  if (done) {
    return (
      <PublicShell>
        <div className="card">
          <EmptyState icon="checkCircle" title="Application received">
            Thanks{form.full_name ? `, ${form.full_name.split(" ")[0]}` : ""}! The hiring team at {job.company_name || "the company"} will be in touch.
            {file && " Your CV is being checked for viruses before anyone opens it."}
            <div style={{ marginTop: "1rem" }}><Link to="/jobs" className="btn btn-secondary btn-sm">See other roles</Link></div>
          </EmptyState>
        </div>
      </PublicShell>
    );
  }

  return (
    <PublicShell>
      <Link to="/jobs" className="back-link"><Icon name="arrowLeft" size={16} /> All jobs</Link>
      <div className="apply-grid">
        <div className="card">
          <h1 style={{ fontSize: "1.5rem" }}>{job.title}</h1>
          <div className="meta-row" style={{ margin: "0.5rem 0 1rem" }}>
            <span><Icon name="building" size={14} />{job.company_name || "Hiring company"}</span>
            <span><Icon name="pin" size={14} />{job.location || "Remote"}</span>
            {job.employment_type && <span><Icon name="briefcase" size={14} />{job.employment_type}</span>}
          </div>
          <p className="muted" style={{ whiteSpace: "pre-wrap" }}>{job.description}</p>
        </div>

        <form className="card" onSubmit={submit}>
          <h2 style={{ marginBottom: "0.25rem" }}>Apply for this job</h2>
          <p className="muted small" style={{ marginBottom: "1rem" }}>No account needed. A CV is optional, but the more you tell us the better. If you use Apply with LinkedIn, attach your CV afterwards.</p>

          {linkedinToken ? (
            <div className="alert alert-success" style={{ marginBottom: "1rem" }}>
              <Icon name="linkedin" size={18} /><span>{emailConfirmed ? "Name and email" : "Name"} confirmed by LinkedIn.</span>
            </div>
          ) : (
            <button type="button" className="btn btn-secondary btn-block" style={{ marginBottom: "1rem" }} onClick={applyWithLinkedIn}>
              <Icon name="linkedin" size={16} /> Apply with LinkedIn
            </button>
          )}

          <div className="form-two">
            <label className="field">
              <span className="field-label">Full name</span>
              <input className="input" value={form.full_name} onChange={update("full_name")} required maxLength={120} readOnly={!!linkedinToken} />
            </label>
            <label className="field">
              <span className="field-label">Email</span>
              <input className="input" type="email" value={form.email} onChange={update("email")} required readOnly={emailConfirmed} />
            </label>
            <label className="field">
              <span className="field-label">Phone <span className="faint">(optional)</span></span>
              <input className="input" type="tel" value={form.phone} onChange={update("phone")} placeholder="+91 98765 43210" />
            </label>
            <label className="field">
              <span className="field-label">LinkedIn profile <span className="faint">(optional)</span></span>
              <input className="input" value={form.linkedin_url} onChange={update("linkedin_url")} placeholder="https://www.linkedin.com/in/your-name" />
            </label>
            <label className="field">
              <span className="field-label">Current company <span className="faint">(optional)</span></span>
              <input className="input" value={form.current_company} onChange={update("current_company")} maxLength={120} />
            </label>
            <label className="field">
              <span className="field-label">Years of experience <span className="faint">(optional)</span></span>
              <input className="input" type="number" min="0" max="60" step="0.5" value={form.experience_years} onChange={update("experience_years")} />
            </label>
            <label className="field">
              <span className="field-label">Location <span className="faint">(optional)</span></span>
              <input className="input" value={form.location} onChange={update("location")} maxLength={120} />
            </label>
            <label className="field">
              <span className="field-label">Notice period <span className="faint">(optional)</span></span>
              <input className="input" value={form.notice_period} onChange={update("notice_period")} placeholder="e.g. 30 days" maxLength={60} />
            </label>
          </div>

          <div className="field">
            <span className="field-label">CV <span className="faint">(optional · PDF, DOC or DOCX · up to 5 MB)</span></span>
            {file ? (
              <div className="file-chip">
                <span className="file-icon">{file.name.split(".").pop().toUpperCase()}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</div>
                  <div className="faint small">{formatBytes(file.size)}</div>
                </div>
                <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => setFile(null)} aria-label="Remove file"><Icon name="x" size={15} /></button>
              </div>
            ) : (
              <div className="dropzone" onClick={() => inputRef.current?.click()} role="button" tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
                onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]); }}>
                <span className="dz-icon"><Icon name="upload" size={22} /></span>
                <strong>Drop your CV here, or click to browse</strong>
              </div>
            )}
            <input ref={inputRef} type="file" accept=".pdf,.doc,.docx" hidden onChange={(e) => { pick(e.target.files[0]); e.target.value = ""; }} />
          </div>

          <label className="field">
            <span className="field-label">Note to the hiring team <span className="faint">(optional)</span></span>
            <textarea className="textarea" rows={4} maxLength={2000} value={form.cover_note} onChange={update("cover_note")} placeholder="Why are you a great fit?" />
          </label>

          {/* Honeypot: invisible to people, tempting to bots. */}
          <input className="hp-field" tabIndex={-1} autoComplete="off" aria-hidden="true" name="website" value={form.website} onChange={update("website")} />

          {error ? (
            <div className="alert alert-danger" style={{ marginBottom: "1rem" }}>
              <Icon name={error.security ? "shield" : "alert"} size={18} />
              <span>{error.security && <strong>Upload blocked for security. </strong>}{error.text}</span>
            </div>
          ) : (
            <div className="security-note" style={{ marginBottom: "1rem" }}>
              <Icon name="shield" size={18} />
              <span>Your CV is checked and virus-scanned before the recruiter can open it.</span>
            </div>
          )}

          <button type="submit" className="btn btn-primary btn-lg btn-block" disabled={submitting}>
            {submitting ? <><span className="spinner" /> Sending…</> : <>Submit application <Icon name="arrowRight" size={16} /></>}
          </button>
        </form>
      </div>
    </PublicShell>
  );
}
