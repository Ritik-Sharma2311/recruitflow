import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ToastProvider } from "./context/ToastContext";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import RecruiterDashboard from "./pages/RecruiterDashboard";
import JobDetail from "./pages/JobDetail";
import CandidateJobs from "./pages/CandidateJobs";
import CandidateApplications from "./pages/CandidateApplications";

function Home() {
  const { isAuthenticated, role } = useAuth();
  if (!isAuthenticated) return <Navigate to="/login" replace />;
  return <Navigate to={role === "recruiter" ? "/recruiter" : "/jobs"} replace />;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />

            <Route element={<ProtectedRoute requiredRole="recruiter"><Layout /></ProtectedRoute>}>
              <Route path="/recruiter" element={<RecruiterDashboard />} />
              <Route path="/recruiter/jobs/:jobId" element={<JobDetail />} />
            </Route>

            <Route element={<ProtectedRoute requiredRole="candidate"><Layout /></ProtectedRoute>}>
              <Route path="/jobs" element={<CandidateJobs />} />
              <Route path="/my-applications" element={<CandidateApplications />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}
