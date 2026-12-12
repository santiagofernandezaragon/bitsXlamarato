// Client de l'API — tot passa per /api (proxy Vite cap al backend)

export interface HealthResponse { status: string }

export interface Patient {
  id: number; code: string; age: number | null; sex: string | null;
  onset_site: string | null; doctor_id: number | null;
}
export interface ProbPeg6m { value: number; ci_low: number; ci_high: number }
export interface TimeToPeg { median: number; ci_low: number; ci_high: number }
export interface FeatureContribution { feature: string; value: number; contribution: string }
export interface PredictResponse {
  prediction_id: string; model_version: string; prob_peg_6m: ProbPeg6m;
  expected_time_to_peg_months: TimeToPeg; confidence: { level: string; reasons: string[] };
  feature_contributions: FeatureContribution[]; risk_band: "low" | "medium" | "high";
  explanation: string;
}
export interface Summary {
  patient: Patient; latest_prediction: PredictResponse | null;
  latest_prediction_at: string | null; n_visits: number; n_entries: number; feedback_pending: number;
}
export interface ChartPoint { date: string; source: string; bulbar?: number | null; fvc_pct?: number | null; weight_kg?: number | null }
export interface PredictionRow {
  id: number; landmark_date: string; model_version: string; triggered_by: string;
  prob_peg_6m: ProbPeg6m | null; expected_time_to_peg_months: TimeToPeg | null; risk_band: string | null;
}
export interface FeedbackRow {
  id: number; prediction_id: number; doctor_id: number; error_type: string; severity: string;
  corrected_value: unknown; reason_text: string | null; created_at: string; reviewed: boolean;
}
export interface VisitBody {
  date: string; bulbar_alsfrs?: number; alsfrs_total?: number; fvc_pct?: number;
  weight_kg?: number; symptoms?: Record<string, unknown> | null; notes?: string;
}

const TOKEN_KEY = "pegals_token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const tok = getToken();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  const res = await fetch(`/api${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  if (res.status === 401) { setToken(null); throw new Error("Sessió caducada"); }
  if (!res.ok) { let msg = `HTTP ${res.status}`; try { msg = (await res.json()).detail ?? msg } catch {} throw new Error(msg); }
  return res.json() as Promise<T>;
}

export const apiClient = {
  health: () => fetch("/api/health").then((r) => r.json()) as Promise<HealthResponse>,
  login: (username: string, password: string) =>
    api<{ access_token: string }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) })
      .then((d) => { setToken(d.access_token); return d; }),
  logout: () => setToken(null),
  me: () => api<{ id: number; username: string; role: string }>("/auth/me"),
  patients: () => api<Patient[]>("/patients"),
  createPatient: (body: { code: string; age?: number; sex?: string; onset_site?: string; height_cm?: number }) =>
    api<Patient>("/patients", { method: "POST", body: JSON.stringify(body) }),
  createUser: (body: { username: string; password: string; role: string; patient_id?: number }) =>
    api<{ id: number; username: string; role: string }>("/users", { method: "POST", body: JSON.stringify(body) }),
  patient: (id: number) => api<Patient>(`/patients/${id}`),
  summary: (id: number) => api<Summary>(`/patients/${id}/summary`),
  charts: (id: number) => api<{ patient_id: number; series: ChartPoint[] }>(`/patients/${id}/charts`),
  predictions: (id: number) => api<PredictionRow[]>(`/patients/${id}/predictions`),
  createVisit: (id: number, body: VisitBody) =>
    api<{ visit_id: number; prediction: PredictResponse | null; prediction_stale: boolean }>(
      `/patients/${id}/visits`, { method: "POST", body: JSON.stringify(body) }),
  createEntry: (id: number, body: { date: string; weight_kg: number; fvc_pct?: number; notes?: string }) =>
    api<{ entry_id: number }>(`/patients/${id}/entries`, { method: "POST", body: JSON.stringify(body) }),
  recalculate: (id: number, sim?: { date?: string; bulbar?: number; fvc_pct?: number; weight_kg?: number }) =>
    api<{ prediction: PredictResponse | null; prediction_stale: boolean; triggered_by: string }>(
      `/patients/${id}/predictions`, { method: "POST", body: sim ? JSON.stringify(sim) : undefined }),
  feedback: (reviewed = false) => api<FeedbackRow[]>(`/feedback?reviewed=${reviewed}`),
  createFeedback: (predictionId: number, body: { error_type: string; severity: string; corrected_value?: unknown; reason_text?: string }) =>
    api<{ id: number }>(`/predictions/${predictionId}/feedback`, { method: "POST", body: JSON.stringify(body) }),
  markReviewed: (id: number) => api<{ id: number; reviewed: boolean }>(`/feedback/${id}`, { method: "PATCH" }),
};
