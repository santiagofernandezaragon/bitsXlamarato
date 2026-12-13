// Client de l'API — tot passa per /api (proxy Vite cap al backend)

export interface HealthResponse { status: string }

export interface ClinicalDates {
  onset_date?: string | null; diagnosis_date?: string | null; peg_date?: string | null; niv_date?: string | null;
}
export interface Patient extends ClinicalDates {
  id: number; code: string; age: number | null; sex: string | null;
  onset_site: string | null; height_cm?: number | null; doctor_id: number | null;
}
// ci_low/ci_high i el temps estimat són opcionals: el model real no en calcula (no s'inventen)
export interface ProbPeg6m { value: number; ci_low?: number | null; ci_high?: number | null }
export interface TimeToPeg { median: number; ci_low: number; ci_high: number }
export interface FeatureContribution {
  feature: string; value: number; contribution: string; label?: string | null; imputed?: boolean;
}
export interface CompetingRisks {
  horizon_months: number; p_peg_first: number; p_niv_first: number; p_death_first: number;
  p_none: number; p_niv_before_peg: number; base_risk?: Record<string, number> | null;
}
export type WindowLabel = "oberta" | "tancant-se" | "risc elevat";
export interface Window { label: WindowLabel; reasons: string[] }
export interface PredictResponse {
  prediction_id: string; model_version: string; prob_peg_6m: ProbPeg6m;
  expected_time_to_peg_months?: TimeToPeg | null; confidence: { level: string; reasons: string[] };
  feature_contributions: FeatureContribution[]; risk_band: "low" | "medium" | "high";
  explanation: string;
  competing?: CompetingRisks | null; horizons?: CompetingRisks[]; time_band?: string | null;
  window?: Window | null; window_contributions?: FeatureContribution[];
  after_event?: boolean; landmark_visit_date?: string | null;
}
export interface Summary {
  patient: Patient; latest_prediction: PredictResponse | null; latest_prediction_db_id: number | null;
  latest_prediction_at: string | null; n_visits: number; n_entries: number; feedback_pending: number;
  account_username?: string | null;   // usuari del pacient a l'app; null = encara no té accés
}
export interface ChartPoint {
  date: string; source: string; bulbar?: number | null; respiratory?: number | null;
  alsfrs_total?: number | null; fvc_pct?: number | null; weight_kg?: number | null;
}
export interface PredictionRow {
  id: number; landmark_date: string; model_version: string; triggered_by: string;
  prob_peg_6m: ProbPeg6m | null; expected_time_to_peg_months: TimeToPeg | null; risk_band: string | null;
  competing?: CompetingRisks | null; window?: Window | null;
}
export interface FeedbackRow {
  id: number; prediction_id: number; doctor_id: number; error_type: string; severity: string;
  corrected_value: unknown; reason_text: string | null; created_at: string; reviewed: boolean;
}
export interface VisitBody {
  date: string; alsfrs_items?: Record<string, number>; bulbar_alsfrs?: number; alsfrs_total?: number; fvc_pct?: number;
  weight_kg?: number; symptoms?: Record<string, unknown> | null; notes?: string;
}

/** [valor, IC baix, IC alt]; null si no es pot calcular. */
export type Metric = [number, number, number] | null;
export type HospitalScores = Record<"peg" | "niv" | "niv_before_peg", { auc: Metric; cal_slope: Metric; cal_intercept: Metric }>;
export interface HospitalReport {
  ok: boolean; error: string | null; format: "long" | "wide" | null;
  mapping: { column: string; n_columns: number; variable: string; manual: boolean }[];
  ignored: { column: string; n_columns: number }[]; missing: string[]; warnings: string[];
  proact_available: boolean; n_patients?: number; n_visits?: number; n_usable_patients?: number;
  outcomes?: { peg: number; niv: number; death: number }; few_events?: boolean;
  results?: Record<string, HospitalScores>;
  trained?: { name: string; sources: Record<string, number>; n_rows: number };
}

const TOKEN_KEY = "pegals_token";
export const getToken = () => localStorage.getItem(TOKEN_KEY);
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY));

async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  // Un formulari amb fitxer porta el seu propi Content-Type: el posa el navegador
  const headers: Record<string, string> = init.body instanceof FormData ? {} : { "Content-Type": "application/json" };
  const tok = getToken();
  if (tok) headers.Authorization = `Bearer ${tok}`;
  const res = await fetch(`/api${path}`, { ...init, headers: { ...headers, ...(init.headers as object) } });
  if (res.status === 401 && tok) { setToken(null); throw new Error("Sessió caducada"); }
  if (!res.ok) { let msg = `HTTP ${res.status}`; try { msg = (await res.json()).detail ?? msg } catch {} throw new Error(msg); }
  return res.json() as Promise<T>;
}

function hospitalForm(file: File, mapping: Record<string, string>) {
  const f = new FormData();
  f.append("file", file);
  f.append("mapping", JSON.stringify(mapping));
  return f;
}

export const apiClient = {
  health: () => fetch("/api/health").then((r) => r.json()) as Promise<HealthResponse>,
  login: (username: string, password: string) =>
    api<{ access_token: string }>("/auth/login", { method: "POST", body: JSON.stringify({ username, password }) })
      .then((d) => { setToken(d.access_token); return d; }),
  register: (username: string, password: string) =>
    api<{ access_token: string }>("/auth/register", { method: "POST", body: JSON.stringify({ username, password }) })
      .then((d) => { setToken(d.access_token); return d; }),
  logout: () => setToken(null),
  me: () => api<{ id: number; username: string; role: string }>("/auth/me"),
  patients: () => api<Patient[]>("/patients"),
  createPatient: (body: { code: string; age?: number; sex?: string; onset_site?: string; height_cm?: number; username?: string } & ClinicalDates) =>
    api<Patient>("/patients", { method: "POST", body: JSON.stringify(body) }),
  updatePatient: (id: number, body: Partial<Omit<Patient, "id" | "code" | "doctor_id">>) =>
    api<{ patient: Patient; prediction: PredictResponse | null; prediction_stale: boolean; prediction_error: string | null }>(
      `/patients/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  createPatientAccount: (id: number, body: { username: string; password: string }) =>
    api<{ username: string; patient_id: number }>(`/patients/${id}/account`, { method: "POST", body: JSON.stringify(body) }),
  linkPatientAccount: (id: number, username: string) =>
    api<{ username: string }>(`/patients/${id}/account`, { method: "PUT", body: JSON.stringify({ username }) }),
  unlinkPatientAccount: (id: number) =>
    api<{ username: string }>(`/patients/${id}/account`, { method: "DELETE" }),
  createUser: (body: { username: string; password: string; role: string; patient_id?: number }) =>
    api<{ id: number; username: string; role: string }>("/users", { method: "POST", body: JSON.stringify(body) }),
  patient: (id: number) => api<Patient>(`/patients/${id}`),
  summary: (id: number) => api<Summary>(`/patients/${id}/summary`),
  charts: (id: number) => api<{ patient_id: number; series: ChartPoint[] }>(`/patients/${id}/charts`),
  predictions: (id: number) => api<PredictionRow[]>(`/patients/${id}/predictions`),
  createVisit: (id: number, body: VisitBody) =>
    api<{ visit_id: number; prediction: PredictResponse | null; prediction_stale: boolean; prediction_error: string | null }>(
      `/patients/${id}/visits`, { method: "POST", body: JSON.stringify(body) }),
  createEntry: (id: number, body: { date: string; weight_kg: number; fvc_pct?: number; notes?: string }) =>
    api<{ entry_id: number }>(`/patients/${id}/entries`, { method: "POST", body: JSON.stringify(body) }),
  recalculate: (id: number, sim?: { date?: string; bulbar?: number; fvc_pct?: number; weight_kg?: number }) =>
    api<{ prediction: PredictResponse | null; prediction_stale: boolean; triggered_by: string }>(
      `/patients/${id}/predictions`, { method: "POST", body: sim ? JSON.stringify(sim) : undefined }),
  feedback: (reviewed = false) => api<FeedbackRow[]>(`/feedback?reviewed=${reviewed}`),
  createFeedback: (predictionId: number, body: { error_type: string; severity: string; corrected_value?: unknown; reason_text?: string }) =>
    api<{ id: number }>(`/predictions/${predictionId}/feedback`, { method: "POST", body: JSON.stringify(body) }),
  hospitalCheck: (file: File, mapping: Record<string, string>) =>
    api<HospitalReport>("/hospital/check", { method: "POST", body: hospitalForm(file, mapping) }),
  hospitalTrain: (file: File, mapping: Record<string, string>) =>
    api<HospitalReport>("/hospital/train", { method: "POST", body: hospitalForm(file, mapping) }),
  hospitalModel: async () => {
    const res = await fetch("/api/hospital/model", { headers: { Authorization: `Bearer ${getToken()}` } });
    if (!res.ok) throw new Error("No s'ha pogut descarregar el model");
    return res.blob();
  },
  markReviewed: (id: number) => api<{ id: number; reviewed: boolean }>(`/feedback/${id}`, { method: "PATCH" }),
};
