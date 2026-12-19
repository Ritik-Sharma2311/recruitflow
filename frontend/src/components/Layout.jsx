import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../utils/theme";
import Avatar from "./Avatar";
import Icon from "./Icon";

const NAV = {
  recruiter: [
    { to: "/recruiter", label: "Dashboard", icon: "grid", end: true },
  ],
  candidate: [
    { to: "/jobs", label: "Find jobs", icon: "search" },
    { to: "/my-applications", label: "My applications", icon: "file" },
  ],
};

function Brand() {
  return (
    <Link to="/" className="brand">
      <span className="brand-mark">R</span>
      RecruitFlow
    </Link>
  );
}

export default function Layout() {
  const { role, user, logout } = useAuth();
  const [theme, setTheme] = useTheme();
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => setOpen(false), [location.pathname]);

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${open ? "open" : ""}`}>
        <Brand />
        <div className="nav-section">{role === "recruiter" ? "Hiring" : "Job search"}</div>
        {(NAV[role] || []).map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => `nav-item ${isActive ? "active" : ""}`}>
            <Icon name={item.icon} />
            {item.label}
          </NavLink>
        ))}

        <div className="nav-section">Security</div>
        <div className="nav-item" style={{ cursor: "default" }} title="Every CV is virus-scanned with ClamAV">
          <Icon name="shield" />
          CVs virus-scanned
        </div>
        {role === "recruiter" && (
          <div className="nav-item" style={{ cursor: "default" }} title="New jobs are shared on LinkedIn automatically">
            <Icon name="linkedin" />
            LinkedIn auto-post
          </div>
        )}

        <div className="sidebar-footer">
          <div className="theme-toggle" role="group" aria-label="Theme">
            <button type="button" className={theme === "light" ? "active" : ""} onClick={() => setTheme("light")}>
              <Icon name="sun" size={14} /> Light
            </button>
            <button type="button" className={theme === "dark" ? "active" : ""} onClick={() => setTheme("dark")}>
              <Icon name="moon" size={14} /> Dark
            </button>
          </div>
          <div className="user-card">
            <Avatar name={user?.full_name || "?"} seed={user?.email} />
            <div className="meta">
              <div className="name">{user?.full_name || "Loading…"}</div>
              <span className={`pill ${role === "recruiter" ? "pill-primary" : "pill-info"}`}>
                {role === "recruiter" ? user?.company_name || "Recruiter" : "Candidate"}
              </span>
            </div>
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={handleLogout} title="Log out" aria-label="Log out">
              <Icon name="logout" size={16} />
            </button>
          </div>
        </div>
      </aside>
      {open && <div className="sidebar-scrim" onClick={() => setOpen(false)} />}

      <div className="main">
        <div className="mobile-bar">
          <button type="button" className="btn btn-ghost btn-icon" onClick={() => setOpen(true)} aria-label="Open menu">
            <Icon name="menu" />
          </button>
          <Brand />
        </div>
        <main className="content" key={location.pathname}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
