import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

export default function NavBar() {
  const { isAuthenticated, role, logout } = useAuth();
  const navigate = useNavigate();

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <nav className="navbar">
      <Link to="/" className="brand">RecruitFlow</Link>
      <div className="nav-links">
        {!isAuthenticated && (
          <>
            <Link to="/login">Login</Link>
            <Link to="/signup">Sign up</Link>
          </>
        )}
        {isAuthenticated && role === "recruiter" && (
          <Link to="/recruiter">Dashboard</Link>
        )}
        {isAuthenticated && role === "candidate" && (
          <>
            <Link to="/jobs">Browse Jobs</Link>
            <Link to="/my-applications">My Applications</Link>
          </>
        )}
        {isAuthenticated && (
          <button onClick={handleLogout} className="link-button">Logout</button>
        )}
      </div>
    </nav>
  );
}
