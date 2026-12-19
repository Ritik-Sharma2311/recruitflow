import { useEffect, useState } from "react";
import { api } from "../api/client";

const STATUS_LABELS = {
  pending: "⏳ Posting to LinkedIn…",
  posted: "✅ Posted to LinkedIn",
  failed: "❌ LinkedIn post failed",
};

// Shows the job's automatic LinkedIn post: a preview styled like a LinkedIn
// feed post, its publishing status, and a retry button if it failed.
export default function LinkedInPostCard({ jobId }) {
  const [post, setPost] = useState(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);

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
    setError("");
    try {
      const { data } = await api.post(`/api/jobs/${jobId}/linkedin/retry`);
      setPost(data);
      setRefreshKey((k) => k + 1); // restart polling until the retry settles
    } catch (err) {
      setError(err.response?.data?.detail || "Retry failed.");
    }
  }

  if (missing) {
    return (
      <section className="card">
        <h3>LinkedIn</h3>
        <p className="muted">LinkedIn auto-posting was off when this job was created.</p>
      </section>
    );
  }
  if (!post) return null;

  const company = post.company_name || "Your company";

  return (
    <section className="card">
      <h3>LinkedIn</h3>
      <p className={`li-status li-status-${post.status}`}>{STATUS_LABELS[post.status]}</p>

      <div className="li-post">
        <div className="li-header">
          <div className="li-avatar">{company.charAt(0).toUpperCase()}</div>
          <div>
            <strong>{company}</strong>
            <span className="li-meta">Company page · {post.posted_at ? "Just now" : "Publishing"} · 🌐</span>
          </div>
        </div>
        <p className="li-text">{post.post_text}</p>
      </div>

      {post.post_url && (
        <p><a href={post.post_url} target="_blank" rel="noreferrer">View on LinkedIn ↗</a></p>
      )}
      {post.status === "failed" && (
        <>
          <p className="error">{post.error}</p>
          <button type="button" onClick={retry}>Retry LinkedIn post</button>
        </>
      )}
      {error && <p className="error">{error}</p>}
      {post.mode === "mock" && (
        <p className="muted">
          Demo mode: the LinkedIn post is simulated and nothing is sent to LinkedIn.
          Set LINKEDIN_MODE=api with an approved LinkedIn app to publish for real.
        </p>
      )}
    </section>
  );
}
