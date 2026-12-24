import { Navigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

// Guards a route by auth state and, optionally, by role (recruiter/candidate),
// so a candidate can't land on recruiter-only screens and vice versa.
export default function ProtectedRoute({ children, requiredRole }) {
  const { isAuthenticated, role } = useAuth();

  if (!isAuthenticated) return <Navigate to="/login" replace />;
  if (requiredRole && role !== requiredRole) return <Navigate to="/jobs" replace />;

  return children;
}
