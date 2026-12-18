import { useEffect, useState } from "react";
import { api } from "../api/client";

export default function CandidateApplications() {
  const [applications, setApplications] = useState([]);

  useEffect(() => {
    api.get("/api/applications/me").then((res) => setApplications(res.data));
  }, []);

  return (
    <div className="page">
      <h2>My Applications</h2>
      {applications.length === 0 && <p>You haven't applied to any jobs yet.</p>}
      <ul className="job-list">
        {applications.map((appItem) => (
          <li key={appItem.id} className="job-list-item card">
            <p>Applied on {new Date(appItem.created_at).toLocaleDateString()}</p>
            {appItem.cover_note && <p>Note: {appItem.cover_note}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}
