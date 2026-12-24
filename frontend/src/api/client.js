import axios from "axios";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

// Longer than the slowest virus scan, so only a stuck server trips it.
export const api = axios.create({ baseURL: API_BASE_URL, timeout: 60000 });

// Attach the JWT (if present) to every request.
api.interceptors.request.use((config) => {
  const token = localStorage.getItem("token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// If the backend says the token is invalid/expired, force a re-login
// instead of silently failing every subsequent call.
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401 && localStorage.getItem("token")) {
      localStorage.removeItem("token");
      localStorage.removeItem("role");
      // Let AuthContext update React state so the UI returns to login.
      window.dispatchEvent(new Event("auth:expired"));
    }
    return Promise.reject(error);
  }
);
