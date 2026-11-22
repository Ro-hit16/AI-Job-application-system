// src/api/client.ts
import axios from "axios";

const BASE_URL = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export const apiClient = axios.create({
  baseURL: `${BASE_URL}/api/v1`,
  headers: { "Content-Type": "application/json" },
});

// Inject JWT token on every request
apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("access_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Redirect to login on 401
apiClient.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401) {
      localStorage.removeItem("access_token");
      window.location.href = "/login";
    }
    return Promise.reject(err);
  }
);

// Blob error responses (used for file downloads, e.g. downloadResume) come
// back as a Blob even on a 4xx, since the request was made with
// responseType: "blob" — axios doesn't parse it as JSON automatically. This
// unwraps the FastAPI `{ detail: "..." }` body so callers can show the real
// error message instead of a generic one.
export async function extractErrorDetail(err: any, fallback: string): Promise<string> {
  const data = err?.response?.data;
  if (data instanceof Blob) {
    try {
      const parsed = JSON.parse(await data.text());
      return parsed?.detail || fallback;
    } catch {
      return fallback;
    }
  }
  return data?.detail || fallback;
}

// ─── Auth ─────────────────────────────────────────────────────────────────────
export const authApi = {
  login: (email: string, password: string) =>
    apiClient.post("/auth/login", new URLSearchParams({ username: email, password }), {
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
    }),
  register: (data: { email: string; full_name: string; password: string }) =>
    apiClient.post("/auth/register", data),
  me: () => apiClient.get("/auth/me"),
};

// ─── Resumes ──────────────────────────────────────────────────────────────────
export const resumesApi = {
  list: () => apiClient.get("/resumes/"),
  upload: (file: File, setPrimary = true) => {
    const fd = new FormData();
    fd.append("file", file);
    return apiClient.post(`/resumes/upload?set_primary=${setPrimary}`, fd, {
      // The apiClient instance defaults to Content-Type: application/json
      // for every request. Overriding it to undefined here is required —
      // not just omitting the header — otherwise that json default wins
      // and axios JSON-stringifies the FormData instead of sending the
      // file. With it explicitly undefined, axios drops the header
      // entirely and the browser sets its own Content-Type for the
      // FormData body, including the boundary=... parameter the backend
      // needs to parse the multipart request. (Setting it to the literal
      // string "multipart/form-data" — the previous code — is what broke
      // this: that string has no boundary, and an explicit header is never
      // overridden by the browser, so the server could never find the file.)
      headers: { "Content-Type": undefined },
    });
  },
  delete: (id: string) => apiClient.delete(`/resumes/${id}`),
  tailorInstant: (data: {
    job_title?: string;
    company?: string;
    job_description: string;
    instructions?: string;
    custom_template?: string;
  }) => apiClient.post("/resumes/tailor-instant", data),
  downloadInstant: (tailorId: string, name?: string) =>
    apiClient.get(`/resumes/instant-download/${tailorId}`, {
      params: name ? { name } : {},
      responseType: "blob",
    }),
  getTemplate: () =>
    apiClient.get<{ template: string; is_custom: boolean; default_template: string }>("/resumes/template"),
  saveTemplate: (template: string) =>
    apiClient.put<{ message: string; template: string; is_custom: boolean }>("/resumes/template", { template }),
  resetTemplate: () =>
    apiClient.delete<{ message: string; template: string; is_custom: boolean }>("/resumes/template"),
};

// ─── Jobs ─────────────────────────────────────────────────────────────────────
export const jobsApi = {
  list: (params?: { portal?: string; status?: string; search?: string; limit?: number; offset?: number }) =>
    apiClient.get("/jobs/", { params }),
  get: (id: string) => apiClient.get(`/jobs/${id}`),
  downloadResume: (jobId: string) =>
    apiClient.get(`/jobs/${jobId}/resume/download`, { responseType: "blob" }),
};

// ─── Applications ─────────────────────────────────────────────────────────────
export const applicationsApi = {
  list: (status?: string) => apiClient.get("/applications/", { params: status ? { status } : {} }),
  pending: () => apiClient.get("/applications/pending"),
  get: (id: string) => apiClient.get(`/applications/${id}`),
  approve: (id: string, decision: string, edit_instructions?: string) =>
    apiClient.post(`/applications/${id}/approve`, { decision, edit_instructions }),
  downloadResume: (id: string) =>
    apiClient.get(`/applications/${id}/resume/download`, { responseType: "blob" }),
  regeneratePdf: (id: string) =>
    apiClient.post(`/applications/${id}/resume/regenerate-pdf`),
  markManuallyApplied: (id: string) => apiClient.post(`/applications/${id}/mark-manual-applied`),
};

// ─── Agents ───────────────────────────────────────────────────────────────────
export const agentsApi = {
  run: (data: { resume_id: string; portals?: string[]; match_threshold?: number }) =>
    apiClient.post("/agents/run", data),
  status: (runId: string) => apiClient.get(`/agents/status/${runId}`),
};

// ─── Notifications ────────────────────────────────────────────────────────────
export const notificationsApi = {
  list: (unreadOnly = false) => apiClient.get("/notifications/", { params: { unread_only: unreadOnly } }),
  markRead: (id: string) => apiClient.patch(`/notifications/${id}/read`),
  markAllRead: () => apiClient.patch("/notifications/read-all"),
};

// ─── Profile ──────────────────────────────────────────────────────────────────
export const profileApi = {
  get: () => apiClient.get<{ has_profile: boolean; has_template: boolean; profile: Record<string, unknown> }>("/profile/"),
  setup: (data: Record<string, unknown>) => apiClient.post<{ message: string; has_profile: boolean; target_roles: string[] }>("/profile/setup", data),
};

export const interviewApi = {
  start: (data: {
    job_id?: string;
    job_title?: string;
    company?: string;
    job_description?: string;
    technical_questions?: number;
    hr_questions?: number;
    resume_id?: string;
  }) => apiClient.post("/interview/start", data),
  answer: (session_id: string, answer: string) =>
    apiClient.post("/interview/answer", { session_id, answer }),
  report: (session_id: string) => apiClient.get(`/interview/report/${session_id}`),
  session: (session_id: string) => apiClient.get(`/interview/session/${session_id}`),
  end: (session_id: string) => apiClient.delete(`/interview/session/${session_id}`),
  jobs: () => apiClient.get("/interview/jobs/list"),
};