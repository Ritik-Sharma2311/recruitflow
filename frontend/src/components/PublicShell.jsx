import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

// Frame for the pages anyone can open (job list, apply form): no sidebar, no login needed.
export default function PublicShell({ children }) {
  const { isAuthenticated } = useAuth();
  return (
    <div className="public-shell">
      <header className="public-bar">
        <Link to="/jobs" className="brand">
          <span className="brand-mark">R</span>
          RecruitFlow
        </Link>
        <Link to={isAuthenticated ? "/recruiter" : "/login"} className="btn btn-secondary btn-sm">
          {isAuthenticated ? "Recruiter dashboard" : "Recruiter login"}
        </Link>
      </header>
      <main className="public-content">{children}</main>
    </div>
  );
}
