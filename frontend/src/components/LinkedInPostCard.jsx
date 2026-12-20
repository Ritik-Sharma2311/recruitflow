import { useEffect, useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { errorMessage } from "../utils/format";
import Icon from "./Icon";

const STATUS = {
  pending: { cls: "pill-warning", label: "Posting…" },
  posted: { cls: "pill-success", label: "Posted" },
  failed: { cls: "pill-danger", label: "Failed" },
};

// The job's automatic LinkedIn post: a preview styled like a LinkedIn feed
// post, its publishing status, and a retry button if it failed.
export default function LinkedInPostCard({ jobId }) {
  const [post, setPost] = useState(null);
  const [missing, setMissing] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);
  const [retrying, setRetrying] = useState(false);
  const toast = useToast();

  useEffect(() => {
    let timer;
    let cancelled = false;

    async function load() {
      try {
        const { data } = await api.get(`/api/jobs/${jobId}/linkedin`);
        if (cancelled) return;
        setPost(data);
        // Publishing happens in the background, so poll until it settles.
        if (data.status === "pending") timer = setTimeout(load, 1500);
      } catch (err) {
        if (!cancelled && err.response?.status === 404) setMissing(true);
      }
    }

    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [jobId, refreshKey]);

  async function retry() {
    setRetrying(true);
    try {
      const { data } = await api.post(`/api/jobs/${jobId}/linkedin/retry`);
      setPost(data);
      setRefreshKey((k) => k + 1); // restart polling until the retry settles
    } catch (err) {
      toast.error("Retry failed", errorMessage(err));
    } finally {
      setRetrying(false);
    }
  }

  const header = (pill) => (
    <div className="card-header">
      <div className="card-title">
        <span style={{ color: "var(--linkedin)", display: "flex" }}><Icon name="linkedin" /></span>
        <h3>LinkedIn post</h3>
      </div>
      {pill}
    </div>
  );

  if (missing) {
    return (
      <div className="card">
        {header(null)}
        <p className="muted small">LinkedIn auto-posting was turned off when this job was created.</p>
      </div>
    );
  }

  if (!post) {
    return (
      <div className="card">
        {header(null)}
        <div className="skeleton" style={{ height: 180 }} />
      </div>
    );
  }

  const company = post.company_name || "Your company";
  const asPerson = post.posted_as === "person";
  const author = asPerson ? post.author_name || "You" : company;
  const status = STATUS[post.status];

  return (
    <div className="card">
      {header(
        <span className={`pill pill-dot ${status.cls}`}>
          {post.status === "pending" && <span className="spinner" style={{ width: 10, height: 10, borderWidth: 1.5 }} />}
          {status.label}
        </span>,
      )}

      <div className="li-post">
        <div className="li-header">
          <div className={`li-avatar${asPerson ? " li-avatar-person" : ""}`}>{author.charAt(0).toUpperCase()}</div>
          <div>
            <strong>{author}</strong>
            <div className="li-meta">{asPerson ? `Your profile · ${post.visibility === "PUBLIC" ? "Public" : "Connections only"}` : "Company page"} · {post.posted_at ? "Just now" : "Publishing"}</div>
          </div>
        </div>
        <p className="li-text">{post.post_text}</p>
        <div className="li-actions" aria-hidden="true">
          <span>Like</span><span>Comment</span><span>Repost</span><span>Send</span>
        </div>
      </div>

      <div className="row wrap" style={{ marginTop: "1rem" }}>
        {post.post_url && (
          <a className="btn btn-secondary btn-sm" href={post.post_url} target="_blank" rel="noreferrer">
            View on LinkedIn <Icon name="external" size={14} />
          </a>
        )}
        {post.status === "failed" && (
          <button type="button" className="btn btn-primary btn-sm" onClick={retry} disabled={retrying}>
            {retrying ? <span className="spinner" /> : <><Icon name="refresh" size={14} /> Retry</>}
          </button>
        )}
      </div>

      {post.status === "failed" && (
        <div className="alert alert-danger" style={{ marginTop: "0.75rem" }}>
          <Icon name="alert" size={18} /><span>{post.error}</span>
        </div>
      )}
      {post.mode === "mock" && (
        <p className="faint small" style={{ marginTop: "0.9rem" }}>
          Demo mode: the post is simulated and nothing is sent to LinkedIn. Set
          LINKEDIN_MODE=api with an approved LinkedIn app to publish for real.
        </p>
      )}
    </div>
  );
}
