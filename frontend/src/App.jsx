import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { ToastProvider } from "./context/ToastContext";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import Login from "./pages/Login";
import Signup from "./pages/Signup";
import RecruiterDashboard from "./pages/RecruiterDashboard";
import JobDetail from "./pages/JobDetail";
import PublicJobs from "./pages/PublicJobs";
import ApplyPage from "./pages/ApplyPage";
import Inbox from "./pages/Inbox";

// Applicants have no accounts: the front door is the public job list.
// Recruiters who are logged in go straight to their dashboard.
function Home() {
  const { isAuthenticated, role } = useAuth();
  return <Navigate to={isAuthenticated && role === "recruiter" ? "/recruiter" : "/jobs"} replace />;
}

export default function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/jobs" element={<PublicJobs />} />
            <Route path="/apply/:jobId" element={<ApplyPage />} />
            <Route path="/login" element={<Login />} />
            <Route path="/signup" element={<Signup />} />

            <Route element={<ProtectedRoute requiredRole="recruiter"><Layout /></ProtectedRoute>}>
              <Route path="/recruiter" element={<RecruiterDashboard />} />
              <Route path="/recruiter/inbox" element={<Inbox />} />
              <Route path="/recruiter/jobs/:jobId" element={<JobDetail />} />
            </Route>

            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}
