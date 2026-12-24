import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useToast } from "../context/ToastContext";
import { errorMessage } from "../utils/format";
import Icon from "./Icon";

// Dashboard card for the recruiter's own LinkedIn connection (OAuth).
export default function LinkedInConnect() {
  const toast = useToast();
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api.get("/api/linkedin/status")
      .then(({ data }) => setStatus(data))
      .catch(() => setStatus({ configured: false, connected: false, mode: "mock" }));
  }, []);

  useEffect(() => { load(); }, [load]);

  async function connect() {
    setBusy(true);
    try {
      const { data } = await api.get("/api/linkedin/connect", { withCredentials: true }); // sets a cookie the callback checks
      window.location.assign(data.url); // LinkedIn's consent page
    } catch (err) {
      toast.error("Couldn't connect LinkedIn", errorMessage(err));
      setBusy(false);
    }
  }

  async function disconnect() {
    if (!window.confirm("Disconnect LinkedIn? New jobs won't be posted to your profile.")) return;
    setBusy(true);
    try {
      await api.delete("/api/linkedin/connection");
      toast.success("LinkedIn disconnected");
      load();
    } catch (err) {
      toast.error("Couldn't disconnect", errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  if (!status) return <div className="card li-connect"><div className="skeleton" style={{ height: 40, flex: 1 }} /></div>;

  const visibility = status.visibility === "PUBLIC" ? "public" : "visible to your connections";
  let title;
  let text;
  let actions = null;

  if (status.mode === "off") {
    title = "LinkedIn posting is off";
    text = "New jobs aren't shared on LinkedIn.";
  } else if (status.connected && status.expired) {
    title = `LinkedIn connection expired${status.name ? ` (${status.name})` : ""}`;
    text = "Reconnect to keep posting new jobs to your profile.";
    actions = <button type="button" className="btn btn-primary btn-sm" onClick={connect} disabled={busy}>Reconnect</button>;
  } else if (status.connected) {
    title = <>Connected as {status.name || "your LinkedIn account"} <span className="pill pill-success pill-dot">Live</span></>;
    text = `New jobs are posted to your LinkedIn profile automatically, ${visibility}.`;
    actions = <button type="button" className="btn btn-secondary btn-sm" onClick={disconnect} disabled={busy}>Disconnect</button>;
  } else if (status.configured) {
    title = "Connect your LinkedIn";
    text = `Jobs you post will be shared on your LinkedIn profile automatically.${status.mode === "mock" ? " Until then, posts are simulated." : ""}`;
    actions = (
      <button type="button" className="btn btn-linkedin btn-sm" onClick={connect} disabled={busy}>
        {busy ? <span className="spinner" /> : <><Icon name="linkedin" size={15} /> Connect LinkedIn</>}
      </button>
    );
  } else {
    title = "LinkedIn is in demo mode";
    text = "Posts are simulated. Add the LinkedIn app's client ID and secret to the server settings to let recruiters connect their accounts.";
  }

  return (
    <div className="card li-connect">
      <div className="li-connect-icon"><Icon name="linkedin" size={20} /></div>
      <div className="li-connect-body">
        <strong>{title}</strong>
        <div className="muted small">{text}</div>
      </div>
      {actions}
    </div>
  );
}
