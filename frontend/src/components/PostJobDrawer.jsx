import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { errorMessage, stageColor } from "../utils/format";
import Icon from "./Icon";
import Sheet from "./Sheet";

const EMPLOYMENT_TYPES = ["Full-time", "Part-time", "Contract", "Internship"];
const DEFAULT_STAGES = ["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected"];
const EMPTY = { title: "", description: "", location: "", employment_type: "Full-time" };

export default function PostJobDrawer({ open, onClose, onCreated }) {
  const [form, setForm] = useState(EMPTY);
  const [stages, setStages] = useState(DEFAULT_STAGES);
  const [newStage, setNewStage] = useState("");
  const [templates, setTemplates] = useState([]);
  const [templateId, setTemplateId] = useState("");
  const [saveTemplate, setSaveTemplate] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  useEffect(() => {
    if (!open) return;
    setForm(EMPTY);
    setStages(DEFAULT_STAGES);
    setTemplateId("");
    setSaveTemplate(false);
    setError("");
    api.get("/api/job-templates").then(({ data }) => setTemplates(data)).catch(() => {});
  }, [open]);

  const update = (field) => (e) => setForm({ ...form, [field]: e.target.value });

  function applyTemplate(id) {
    setTemplateId(id);
    const t = templates.find((x) => x.id === id);
    if (t) setForm((f) => ({ ...f, title: t.title_template, description: t.description_template }));
  }

  function addStage(e) {
    e.preventDefault();
    const name = newStage.trim();
    if (!name || stages.some((s) => s.toLowerCase() === name.toLowerCase())) return;
    // Keep terminal stages (Hired/Rejected) at the end.
    const terminal = stages.filter((s) => ["hired", "rejected"].includes(s.toLowerCase()));
    const middle = stages.filter((s) => !terminal.includes(s));
    setStages([...middle, name, ...terminal]);
    setNewStage("");
  }

  async function submit(e) {
    e.preventDefault();
    if (stages.length < 2) {
      setError("A pipeline needs at least two stages.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const { data } = await api.post("/api/jobs", {
        ...form,
        template_id: templateId || null,
        pipeline_stages: stages,
      });
      if (saveTemplate) {
        // After the job, so a failed job doesn't leave a template behind.
        await api.post("/api/job-templates", {
          name: form.title,
          source: "linkedin",
          title_template: form.title,
          description_template: form.description,
        }).catch(() => toast.error("The template wasn't saved", "The job was still published."));
      }
      toast.success("Job published", "It's being shared on LinkedIn automatically.");
      onCreated(data);
      onClose();
    } catch (err) {
      setError(errorMessage(err, "Could not create the job."));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Sheet
      open={open}
      onClose={onClose}
      variant="drawer"
      title="Post a new job"
      subtitle="It goes live for candidates and is shared on LinkedIn automatically."
      footer={
        <>
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" form="post-job-form" className="btn btn-primary" disabled={saving}>
            {saving ? <span className="spinner" /> : <><Icon name="zap" size={16} /> Publish job</>}
          </button>
        </>
      }
    >
      <form id="post-job-form" onSubmit={submit}>
        {templates.length > 0 && (
          <label className="field">
            <span className="field-label">Start from a template</span>
            <select className="select" value={templateId} onChange={(e) => applyTemplate(e.target.value)}>
              <option value="">Blank job</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </select>
          </label>
        )}

        <label className="field">
          <span className="field-label">Job title</span>
          <input className="input" value={form.title} onChange={update("title")} placeholder="e.g. Senior Backend Engineer" required />
        </label>

        <label className="field">
          <span className="field-label">Description</span>
          <textarea className="textarea" rows={6} value={form.description} onChange={update("description")}
            placeholder="What will they do? What are you looking for?" required />
          <span className="field-hint">{form.description.length} characters · the first 1,200 go into the LinkedIn post</span>
        </label>

        <label className="field">
          <span className="field-label">Location</span>
          <div className="input-icon">
            <Icon name="pin" size={16} />
            <input className="input" value={form.location} onChange={update("location")} placeholder="Bengaluru · Remote · Hybrid" />
          </div>
        </label>

        <div className="field">
          <span className="field-label">Employment type</span>
          <div className="chips">
            {EMPLOYMENT_TYPES.map((t) => (
              <button key={t} type="button" className={`chip ${form.employment_type === t ? "active" : ""}`}
                onClick={() => setForm({ ...form, employment_type: t })}>{t}</button>
            ))}
          </div>
        </div>

        <div className="field">
          <span className="field-label">Hiring pipeline</span>
          <span className="field-hint">Candidates move through these stages on the job's board. Remove or add your own.</span>
          <div className="chips" style={{ marginTop: "0.3rem" }}>
            {stages.map((s) => (
              <span key={s} className="chip" style={{ cursor: "default", display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <span style={{ width: 8, height: 8, borderRadius: "50%", background: stageColor(s) }} />
                {s}
                <button type="button" onClick={() => setStages(stages.filter((x) => x !== s))}
                  aria-label={`Remove ${s}`} style={{ border: "none", background: "none", color: "inherit", cursor: "pointer", padding: 0, display: "flex" }}>
                  <Icon name="x" size={13} />
                </button>
              </span>
            ))}
          </div>
          <div className="row" style={{ marginTop: "0.5rem" }}>
            <input className="input" value={newStage} onChange={(e) => setNewStage(e.target.value)}
              placeholder="Add a stage, e.g. Technical test" onKeyDown={(e) => e.key === "Enter" && addStage(e)} />
            <button type="button" className="btn btn-secondary" onClick={addStage}><Icon name="plus" size={16} /> Add</button>
          </div>
        </div>

        <label className="row small" style={{ cursor: "pointer", marginBottom: "1rem" }}>
          <input type="checkbox" checked={saveTemplate} onChange={(e) => setSaveTemplate(e.target.checked)} />
          Save title and description as a reusable template
        </label>

        <div className="alert alert-info">
          <Icon name="linkedin" size={18} />
          <span>When you publish, a LinkedIn post is created from this job automatically, so you don't have to post it yourself.</span>
        </div>

        {error && (
          <div className="alert alert-danger" style={{ marginTop: "1rem" }}>
            <Icon name="alert" size={18} /><span>{error}</span>
          </div>
        )}
      </form>
    </Sheet>
  );
}
