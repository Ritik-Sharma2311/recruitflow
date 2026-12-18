import { useEffect, useState } from "react";
import { api } from "../api/client";
import { downloadCv } from "../api/downloadCv";

export default function CandidateApplications() {
  const [applications, setApplications] = useState([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.get("/api/applications/me").then((res) => setApplications(res.data));
  }, []);

  async function handleDownloadCv(applicationId) {
    setError("");
    try {
      await downloadCv(applicationId);
    } catch {
      setError("Could not download your CV. Please try again.");
    }
  }

  return (
    <div className="page">
      <h2>My Applications</h2>
      {error && <p className="error">{error}</p>}
      {applications.length === 0 && <p>You haven't applied to any jobs yet.</p>}
      <ul className="job-list">
        {applications.map((appItem) => (
          <li key={appItem.id} className="job-list-item card">
            <p>Applied on {new Date(appItem.created_at).toLocaleDateString()}</p>
            {appItem.cover_note && <p>Note: {appItem.cover_note}</p>}
            <button type="button" onClick={() => handleDownloadCv(appItem.id)}>
              Download my CV
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
