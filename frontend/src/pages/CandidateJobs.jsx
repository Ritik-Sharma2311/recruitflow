import { useEffect, useState } from "react";
import { api } from "../api/client";

export default function CandidateJobs() {
  const [jobs, setJobs] = useState([]);
  const [applyingTo, setApplyingTo] = useState(null);
  const [cvFile, setCvFile] = useState(null);
  const [coverNote, setCoverNote] = useState("");
  const [message, setMessage] = useState("");

  async function loadJobs() {
    const { data } = await api.get("/api/jobs");
    setJobs(data);
  }

  useEffect(() => {
    loadJobs();
  }, []);

  function startApply(jobId) {
    setApplyingTo(jobId);
    setCvFile(null);
    setCoverNote("");
    setMessage("");
  }

  async function submitApplication(e) {
    e.preventDefault();
    if (!cvFile) {
      setMessage("Please attach your CV (PDF or Word).");
      return;
    }
    const formData = new FormData();
    formData.append("job_id", applyingTo);
    formData.append("cover_note", coverNote);
    formData.append("cv", cvFile);

    try {
      await api.post("/api/applications", formData, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      setMessage("Application submitted!");
      setApplyingTo(null);
    } catch (err) {
      setMessage(err.response?.data?.detail || "Could not submit application.");
    }
  }

  return (
    <div className="page">
      <h2>Open Jobs</h2>
      {jobs.length === 0 && <p>No open jobs right now.</p>}
      <ul className="job-list">
        {jobs.map((job) => (
          <li key={job.id} className="job-list-item card">
            <h3>{job.title}</h3>
            <p>{job.location} · {job.employment_type || "—"}</p>
            <p>{job.description}</p>

            {applyingTo === job.id ? (
              <form onSubmit={submitApplication} className="apply-form">
                <label>
                  CV (PDF/Word)
                  <input
                    type="file"
                    accept=".pdf,.doc,.docx"
                    onChange={(e) => setCvFile(e.target.files[0])}
                    required
                  />
                </label>
                <label>
                  Cover note (optional)
                  <textarea value={coverNote} onChange={(e) => setCoverNote(e.target.value)} rows={3} />
                </label>
                <button type="submit">Submit application</button>
                <button type="button" onClick={() => setApplyingTo(null)}>Cancel</button>
              </form>
            ) : (
              <button onClick={() => startApply(job.id)}>Apply</button>
            )}
          </li>
        ))}
      </ul>
      {message && <p className="notice">{message}</p>}
    </div>
  );
}
