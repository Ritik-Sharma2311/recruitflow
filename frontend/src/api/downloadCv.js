import { api } from "./client";

// CVs are served from an authenticated endpoint (not a raw static path),
// so a plain <a href> won't carry the auth token. Fetch as a blob instead
// and trigger the download from that.
export async function downloadCv(applicationId) {
  const res = await api.get(`/api/applications/${applicationId}/cv`, { responseType: "blob" });
  const contentDisposition = res.headers["content-disposition"] || "";
  const match = contentDisposition.match(/filename="?([^";]+)"?/);
  const filename = match ? match[1] : "cv";

  const url = window.URL.createObjectURL(res.data);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Revoking right after click() can cancel the download in some browsers,
  // so give it a moment first.
  setTimeout(() => window.URL.revokeObjectURL(url), 1000);
}
