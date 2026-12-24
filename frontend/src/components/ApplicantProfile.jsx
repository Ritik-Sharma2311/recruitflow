import { cvBlockedReason, isCvReady } from "./ScanBadge";
import Icon from "./Icon";
import SourceBadge from "./SourceBadge";
import { profileCompleteness, requestCvLink } from "../utils/source";

function Row({ icon, label, children }) {
  return (
    <div className="profile-row">
      <span className="profile-label"><Icon name={icon} size={14} /> {label}</span>
      <span className="profile-value">{children || <span className="faint">Not given</span>}</span>
    </div>
  );
}

// Everything known about one applicant, in one place, whichever way they came
// in. With no CV, this profile (and the LinkedIn link) is what the recruiter has.
export default function ApplicantProfile({ app, onDownload, onDelete }) {
  const { have, total } = profileCompleteness(app);
  const requestLink = !app.has_cv ? requestCvLink(app, app.job_title) : null;

  return (
    <div className="stack" style={{ gap: "1.25rem" }}>
      <div className="row wrap" style={{ gap: "0.5rem" }}>
        <SourceBadge source={app.source} demo={app.is_demo} />
        {app.linkedin_verified && <span className="pill pill-success"><Icon name="check" size={12} /> LinkedIn verified</span>}
        {app.source === "email" && <span className="pill pill-warning" title="The From address of an email can be faked">Sender not verified</span>}
        <span className="faint small">{have} of {total} details</span>
      </div>

      <div className="card" style={{ padding: "0.5rem 1rem", background: "var(--surface-2)" }}>
        <Row icon="mail" label="Email">{app.candidate_email && <a href={`mailto:${app.candidate_email}`}>{app.candidate_email}</a>}</Row>
        <Row icon="message" label="Phone">{app.applicant_phone && <a href={`tel:${app.applicant_phone.replace(/\s/g, "")}`}>{app.applicant_phone}</a>}</Row>
        <Row icon="linkedin" label="LinkedIn">
          {app.linkedin_url && <a href={app.linkedin_url} target="_blank" rel="noopener noreferrer nofollow">{app.linkedin_url.replace("https://www.", "")} <Icon name="external" size={12} /></a>}
        </Row>
        <Row icon="building" label="Company">{app.current_company}</Row>
        <Row icon="briefcase" label="Experience">{app.experience_years != null && `${app.experience_years} years`}</Row>
        <Row icon="pin" label="Location">{app.location}</Row>
        <Row icon="calendar" label="Notice period">{app.notice_period}</Row>
      </div>

      <div>
        <div className="field-label" style={{ marginBottom: "0.5rem" }}>
          {app.source === "linkedin_comment" ? "Their LinkedIn comment" : app.source === "email" ? "Their email" : "Cover note"}
        </div>
        <div className="card" style={{ background: "var(--surface-2)", padding: "1rem" }}>
          <p className={app.cover_note ? "" : "faint"} style={{ whiteSpace: "pre-wrap" }}>{app.cover_note || "No note."}</p>
        </div>
      </div>

      {app.recruiter_notes && (
        <div className="alert alert-warning"><Icon name="alert" size={18} /><span>{app.recruiter_notes}</span></div>
      )}

      {app.has_cv ? (
        <div className="row" style={{ justifyContent: "space-between" }}>
          <div className="security-note" style={{ flex: 1 }}>
            <Icon name="shield" size={18} />
            <span>{app.cv_scan_status === "clean" ? "This CV passed the file-type check and a malware scan." : cvBlockedReason(app)}</span>
          </div>
          <button type="button" className="btn btn-primary" style={{ marginLeft: "0.75rem" }} onClick={() => onDownload(app)} disabled={!isCvReady(app)}>
            <Icon name="download" size={16} /> Download CV
          </button>
        </div>
      ) : (
        <div className="alert alert-info">
          <Icon name="file" size={18} />
          <span>
            {app.cv_scan_status === "none" ? "No CV was supplied. " : `${cvBlockedReason(app)} `}
            {app.linkedin_url ? "Use their LinkedIn profile above to review them. " : ""}
            {requestLink && <a href={requestLink}>Email them to ask for a CV</a>}
          </span>
        </div>
      )}

      {onDelete && (
        <button type="button" className="btn btn-ghost btn-sm" style={{ alignSelf: "flex-start", color: "var(--danger)" }}
          onClick={() => window.confirm(`Delete ${app.candidate_name} and their CV? This can't be undone.`) && onDelete(app)}>
          Delete applicant
        </button>
      )}
    </div>
  );
}
