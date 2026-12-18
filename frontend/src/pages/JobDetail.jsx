import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api/client";

export default function JobDetail() {
  const { jobId } = useParams();
  const [job, setJob] = useState(null);
  const [applications, setApplications] = useState([]);
  const [stages, setStages] = useState([]);
  const [funnel, setFunnel] = useState([]);

  async function loadAll() {
    const [jobRes, appsRes, stagesRes, funnelRes] = await Promise.all([
      api.get(`/api/jobs/${jobId}`),
      api.get(`/api/applications/job/${jobId}`),
      api.get(`/api/applications/job/${jobId}/stages`),
      api.get(`/api/analytics/jobs/${jobId}/funnel`),
    ]);
    setJob(jobRes.data);
    setApplications(appsRes.data);
    setStages(stagesRes.data);
    setFunnel(funnelRes.data.funnel || []);
  }

  useEffect(() => {
    loadAll();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [jobId]);

  async function moveStage(applicationId, stageId) {
    await api.patch(`/api/applications/${applicationId}/stage`, { stage_id: stageId });
    loadAll();
  }

  const stageName = (id) => stages.find((s) => s.id === id)?.name || "—";

  // CVs are served from an authenticated endpoint (not a raw static path),
  // so a plain <a href> won't carry the auth token. Fetch as a blob instead
  // and trigger the download from that.
  async function downloadCv(applicationId) {
    const res = await api.get(`/api/applications/${applicationId}/cv`, { responseType: "blob" });
    const contentDisposition = res.headers["content-disposition"] || "";
    const match = contentDisposition.match(/filename="?([^"]+)"?/);
    const filename = match ? match[1] : "cv";

    const url = window.URL.createObjectURL(res.data);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    link.click();
    window.URL.revokeObjectURL(url);
  }

  return (
    <div className="page">
      {job && (
        <>
          <h2>{job.title}</h2>
          <p>{job.location} · {job.employment_type || "—"} · {job.status}</p>
          <p>{job.description}</p>
        </>
      )}

      <section>
        <h3>Pipeline funnel</h3>
        <div className="funnel-row">
          {funnel.map((f) => (
            <div key={f.stage} className="funnel-cell">
              <span className="stat-value">{f.count}</span>
              <span className="stat-label">{f.stage}</span>
            </div>
          ))}
        </div>
      </section>

      <section>
        <h3>Candidates ({applications.length})</h3>
        {applications.length === 0 && <p>No applications yet.</p>}
        <table className="applications-table">
          <thead>
            <tr>
              <th>Candidate ID</th>
              <th>Current stage</th>
              <th>CV</th>
              <th>Move to</th>
            </tr>
          </thead>
          <tbody>
            {applications.map((appItem) => (
              <tr key={appItem.id}>
                <td>{appItem.candidate_id.slice(0, 8)}…</td>
                <td>{stageName(appItem.current_stage_id)}</td>
                <td>
                  <button type="button" onClick={() => downloadCv(appItem.id)}>
                    Download CV
                  </button>
                </td>
                <td>
                  <select
                    value={appItem.current_stage_id || ""}
                    onChange={(e) => moveStage(appItem.id, e.target.value)}
                  >
                    {stages.map((s) => (
                      <option key={s.id} value={s.id}>{s.name}</option>
                    ))}
                  </select>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
