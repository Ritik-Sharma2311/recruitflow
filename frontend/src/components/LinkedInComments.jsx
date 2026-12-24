import { useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { errorMessage } from "../utils/format";
import Icon from "./Icon";
import Sheet from "./Sheet";

const HINT = `Name | comment
Name | https://www.linkedin.com/in/their-profile | comment`;

// Turns comments on the job's LinkedIn post into applicants: read straight from
// LinkedIn when the app has permission, or pasted in by the recruiter.
export default function LinkedInComments({ jobId, onImported }) {
  const [syncing, setSyncing] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState(null);
  const toast = useToast();

  function report(data) {
    const msg = data.created
      ? `${data.created} new applicant${data.created === 1 ? "" : "s"} added${data.duplicates ? `, ${data.duplicates} already known` : ""}.`
      : data.fetched ? "Nothing new: everyone is already in your inbox." : "No comments yet.";
    setNotice({ tone: "success", text: `${msg} ${data.source === "mock" ? "(Demo comments: LinkedIn is in mock mode.)" : ""}` });
    toast.success("LinkedIn comments", msg);
    onImported?.();
  }

  async function sync() {
    setSyncing(true);
    setNotice(null);
    try {
      const { data } = await api.post(`/api/jobs/${jobId}/linkedin/comments/sync`);
      report(data);
    } catch (err) {
      setNotice({ tone: "warning", text: errorMessage(err, "Couldn't read the comments.") });
    } finally {
      setSyncing(false);
    }
  }

  async function importPasted(e) {
    e.preventDefault();
    setSaving(true);
    try {
      const { data } = await api.post(`/api/jobs/${jobId}/linkedin/comments/import`, { text });
      report(data);
      setPasteOpen(false);
      setText("");
    } catch (err) {
      toast.error("Couldn't import", errorMessage(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="card">
      <div className="card-header">
        <div className="card-title"><Icon name="message" /><h3>LinkedIn comments</h3></div>
      </div>
      <p className="muted small" style={{ marginBottom: "0.9rem" }}>
        People who comment on your post are added as applicants, with any email, phone or profile link found in their comment.
      </p>
      <div className="row wrap" style={{ gap: "0.5rem" }}>
        <button type="button" className="btn btn-primary btn-sm" onClick={sync} disabled={syncing}>
          {syncing ? <span className="spinner" /> : <Icon name="refresh" size={15} />} Sync comments
        </button>
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setPasteOpen(true)}>
          <Icon name="file" size={15} /> Paste comments
        </button>
      </div>
      {notice && (
        <div className={`alert alert-${notice.tone}`} style={{ marginTop: "0.9rem" }}>
          <Icon name={notice.tone === "success" ? "checkCircle" : "alert"} size={18} /><span>{notice.text}</span>
        </div>
      )}

      <Sheet open={pasteOpen} onClose={() => setPasteOpen(false)} title="Paste LinkedIn comments"
        footer={<>
          <button type="button" className="btn btn-secondary" onClick={() => setPasteOpen(false)}>Cancel</button>
          <button type="submit" form="paste-form" className="btn btn-primary" disabled={saving || !text.trim()}>
            {saving ? <span className="spinner" /> : "Add as applicants"}
          </button>
        </>}>
        <form id="paste-form" onSubmit={importPasted}>
          <p className="muted small" style={{ marginBottom: "0.75rem" }}>Copy comments from LinkedIn and paste them here, one per line, as:</p>
          <pre className="code-hint">{HINT}</pre>
          <textarea className="textarea" rows={10} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Sneha Rao | Very interested! sneha@example.com" />
        </form>
      </Sheet>
    </div>
  );
}
