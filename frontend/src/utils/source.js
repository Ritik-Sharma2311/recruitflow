// Where an applicant came from.
export const SOURCES = {
  website: { label: "Website form", icon: "file", cls: "pill-primary" },
  email: { label: "Email", icon: "mail", cls: "pill-info" },
  linkedin_comment: { label: "LinkedIn comment", icon: "linkedin", cls: "pill-linkedin" },
};

export const SOURCE_FILTERS = [
  { value: "", label: "All sources" },
  { value: "website", label: "Website form" },
  { value: "email", label: "Email" },
  { value: "linkedin_comment", label: "LinkedIn comments" },
];

// Short summary of what we know about an applicant besides the CV.
export function profileCompleteness(app) {
  const fields = [
    app.candidate_email, app.applicant_phone, app.linkedin_url,
    app.current_company, app.experience_years != null, app.location, app.notice_period,
  ];
  const have = fields.filter(Boolean).length;
  return { have, total: fields.length };
}

// A ready-made email asking an applicant without a CV to send one.
export function requestCvLink(app, jobTitle) {
  if (!app.candidate_email) return null;
  const subject = `Your application${jobTitle ? ` for ${jobTitle}` : ""}: could you send your CV?`;
  const body = `Hi ${app.candidate_name || ""},\n\nThanks for your interest${jobTitle ? ` in the ${jobTitle} role` : ""}. Could you reply with your CV attached so we can take this forward?\n\nThank you!`;
  return `mailto:${app.candidate_email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
