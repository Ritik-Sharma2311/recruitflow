import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { errorMessage, formatBytes } from "../utils/format";
import Avatar from "./Avatar";
import Icon from "./Icon";
import Sheet from "./Sheet";

const ALLOWED = ["pdf", "doc", "docx"];
const MAX_BYTES = 5 * 1024 * 1024;

// Quick checks in the browser for a friendly message. The server still does
// the real validation (file signature + malware scan).
function checkFile(file) {
  const ext = file.name.split(".").pop()?.toLowerCase();
  if (!ALLOWED.includes(ext)) return "Please upload a PDF or Word document (.pdf, .doc, .docx).";
  if (file.size === 0) return "That file is empty.";
  if (file.size > MAX_BYTES) return `That file is ${formatBytes(file.size)}. The limit is 5 MB.`;
  return null;
}

export default function ApplyModal({ job, onClose, onApplied }) {
  const [file, setFile] = useState(null);
  const [coverNote, setCoverNote] = useState("");
  const [dragOver, setDragOver] = useState(false);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const inputRef = useRef(null);
  const toast = useToast();

  useEffect(() => {
    setFile(null);
    setCoverNote("");
    setError(null);
  }, [job]);

  function pick(f) {
    if (!f) return;
    const problem = checkFile(f);
    setError(problem ? { text: problem } : null);
    setFile(problem ? null : f);
  }

  async function submit(e) {
    e.preventDefault();
    if (!file) {
      setError({ text: "Attach your CV to apply." });
      return;
    }
    const formData = new FormData();
    formData.append("job_id", job.id);
    formData.append("cover_note", coverNote);
    formData.append("cv", file);

    setSubmitting(true);
    setError(null);
    try {
      await api.post("/api/applications", formData, { headers: { "Content-Type": "multipart/form-data" } });
      toast.success("Application submitted", "Your CV is being scanned for viruses.");
      onApplied(job.id);
      onClose();
    } catch (err) {
      const text = errorMessage(err, "Could not submit your application.");
      const security = /malware|signature|scan|spoofed|not a valid|not a word/i.test(text);
      setError({ text, security });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Sheet
      open={!!job}
      onClose={onClose}
      title="Apply for this job"
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" form="apply-form" className="btn btn-primary" disabled={submitting}>
            {submitting ? <><span className="spinner" /> Scanning & sending…</> : <><Icon name="arrowRight" size={16} /> Submit application</>}
          </button>
        </>
      }
    >
      {job && (
        <form id="apply-form" onSubmit={submit}>
          <div className="row" style={{ gap: "0.8rem", marginBottom: "1.25rem" }}>
            <Avatar name={job.company_name || job.title} square size="lg" />
            <div>
              <div style={{ fontWeight: 700 }}>{job.title}</div>
              <div className="muted small">{job.company_name || "Hiring company"} · {job.location || "Remote"}</div>
            </div>
          </div>

          <div className="field">
            <span className="field-label">Your CV</span>
            {file ? (
              <div className="file-chip">
                <span className="file-icon">{file.name.split(".").pop().toUpperCase()}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{file.name}</div>
                  <div className="faint small">{formatBytes(file.size)}</div>
                </div>
                <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={() => setFile(null)} aria-label="Remove file">
                  <Icon name="x" size={15} />
                </button>
              </div>
            ) : (
              <div
                className={`dropzone ${dragOver ? "active" : ""}`}
                onClick={() => inputRef.current?.click()}
                onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => { e.preventDefault(); setDragOver(false); pick(e.dataTransfer.files[0]); }}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => e.key === "Enter" && inputRef.current?.click()}
              >
                <span className="dz-icon"><Icon name="upload" size={22} /></span>
                <strong>Drop your CV here, or click to browse</strong>
                <span className="faint small">PDF, DOC or DOCX · up to 5 MB</span>
              </div>
            )}
            <input ref={inputRef} type="file" accept=".pdf,.doc,.docx" hidden onChange={(e) => { pick(e.target.files[0]); e.target.value = ""; }} />
          </div>

          <label className="field">
            <span className="field-label">Cover note <span className="faint">(optional)</span></span>
            <textarea className="textarea" rows={4} maxLength={2000} value={coverNote}
              onChange={(e) => setCoverNote(e.target.value)} placeholder="Why are you a great fit?" />
            <span className="field-hint" style={{ textAlign: "right" }}>{coverNote.length}/2000</span>
          </label>

          {error ? (
            <div className="alert alert-danger">
              <Icon name={error.security ? "shield" : "alert"} size={18} />
              <span>
                {error.security && <strong>Upload blocked for security. </strong>}
                {error.text}
              </span>
            </div>
          ) : (
            <div className="security-note">
              <Icon name="shield" size={18} />
              <span>Your CV is checked and virus-scanned before the recruiter can open it.</span>
            </div>
          )}
        </form>
      )}
    </Sheet>
  );
}
