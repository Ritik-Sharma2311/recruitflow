import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "../api/client";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [token, setToken] = useState(localStorage.getItem("token"));
  const [role, setRole] = useState(localStorage.getItem("role"));
  const [user, setUser] = useState(null);

  const logout = useCallback(() => {
    localStorage.removeItem("token");
    localStorage.removeItem("role");
    setToken(null);
    setRole(null);
    setUser(null);
  }, []);

  // A 401 anywhere (expired/invalid token) logs the user out.
  useEffect(() => {
    window.addEventListener("auth:expired", logout);
    return () => window.removeEventListener("auth:expired", logout);
  }, [logout]);

  // Load the profile (name, company) for the sidebar and greetings.
  useEffect(() => {
    if (!token) return;
    api.get("/api/auth/me").then(({ data }) => setUser(data)).catch(() => {});
  }, [token]);

  async function login(email, password) {
    const { data } = await api.post("/api/auth/login", { email, password });
    localStorage.setItem("token", data.access_token);
    localStorage.setItem("role", data.role);
    setToken(data.access_token);
    setRole(data.role);
    return data.role;
  }

  async function signup({ email, password, full_name, role: signupRole, company_name, headline }) {
    await api.post("/api/auth/signup", {
      email,
      password,
      full_name,
      role: signupRole,
      company_name: signupRole === "recruiter" ? company_name : null,
      headline: signupRole === "candidate" ? headline : null,
    });
  }

  const value = { token, role, user, isAuthenticated: !!token, login, signup, logout };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
