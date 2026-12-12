import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid, Bar, BarChart, Cell } from "recharts";
import { apiClient, type ChartPoint, type PredictionRow, type Summary } from "../api";

const BAND_COLOR: Record<string, string> = { low: "#16a34a", medium: "#ca8a04", high: "#dc2626" };
const ERROR_TYPES = ["sobreprediccio", "infraprediccio", "moment_equivocat", "dades_incorrectes"];

// Tooltip de contribucions: mostra contribució signada + valor real de la feature
function ContribTooltip({ active, payload }: { active?: boolean; payload?: { payload: { feature: string; value: number; contribution: number } }[] }) {
  if (!active || !payload?.length) return null;
  const f = payload[0].payload;
  return (
    <div className="bg-white border rounded shadow px-2 py-1 text-sm">
      <b>{f.feature}</b> · valor {f.value} · contribució {f.contribution >= 0 ? "+" : ""}{f.contribution.toFixed(3)}
    </div>
  );
}

export default function PatientDetail() {
  const { id } = useParams();
  const pid = Number(id);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [series, setSeries] = useState<ChartPoint[]>([]);
  const [preds, setPreds] = useState<PredictionRow[]>([]);
  const [view, setView] = useState<"prob" | "time">("prob");
  const [error, setError] = useState("");
  const [sim, setSim] = useState<{ prob: number | null; band: string | null; text: string } | null>(null);
  const [simFvcDrop, setSimFvcDrop] = useState("10");
  const [fbOpen, setFbOpen] = useState(false);
  const [fb, setFb] = useState({ error_type: ERROR_TYPES[0], severity: "lleu", corrected: "", reason: "" });
  const [fbMsg, setFbMsg] = useState("");

  const load = () =>
    Promise.all([apiClient.summary(pid), apiClient.charts(pid), apiClient.predictions(pid)])
      .then(([s, c, p]) => { setSummary(s); setSeries(c.series); setPreds(p); })
      .catch((e) => setError(e.message));

  useEffect(() => { setError(""); load(); }, [pid]);

  async function recalc() {
    setSim(null);
    await apiClient.recalculate(pid);
    load();
  }

  async function whatIf() {
    const cur = series.filter((s) => s.fvc_pct != null).pop()?.fvc_pct;
    const fvcSim = cur != null ? Number((cur * (1 - Number(simFvcDrop) / 100)).toFixed(1)) : undefined;
    const r = await apiClient.recalculate(pid, { fvc_pct: fvcSim });
    const p = r.prediction;
    setSim(p ? { prob: p.prob_peg_6m.value, band: p.risk_band, text: `FVC ${cur?.toFixed(0)}% → ${fvcSim}%` } : null);
  }

  async function submitFeedback(e: FormEvent) {
    e.preventDefault();
    if (!summary?.latest_prediction) return;
    await apiClient.createFeedback(Number(summary.latest_prediction.prediction_id), {
      error_type: fb.error_type, severity: fb.severity,
      corrected_value: fb.corrected ? { valor: fb.corrected } : undefined,
      reason_text: fb.reason || undefined,
    });
    setFbMsg("Feedback registrat (no altera la predicció automàticament).");
    setFbOpen(false);
  }

  if (error) return <main className="p-8"><p className="text-red-600">{error}</p></main>;
  if (!summary) return <main className="p-8">Carregant…</main>;
  const pred = summary.latest_prediction;

  return (
    <main className="max-w-5xl mx-auto p-4 sm:p-8 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-bold">{summary.patient.code}</h1>
        <div className="flex gap-2">
          <Link to={`/patients/${pid}/visit`} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">
            + Visita
          </Link>
          <Link to="/" className="px-4 py-2 border rounded">← Llista</Link>
        </div>
      </header>

      {/* Predicció destacada amb commutador temps/necessitat (punt 3.6) */}
      {pred && (
        <section className="bg-white shadow rounded-lg p-6">
          <div className="flex gap-2 mb-4">
            <button onClick={() => setView("prob")}
                    className={`px-3 py-1 rounded ${view === "prob" ? "bg-blue-600 text-white" : "bg-gray-100"}`}>
              Necessitat (prob 6m)
            </button>
            <button onClick={() => setView("time")}
                    className={`px-3 py-1 rounded ${view === "time" ? "bg-blue-600 text-white" : "bg-gray-100"}`}>
              Temps estimat
            </button>
          </div>
          <div className="flex items-center gap-4">
            <span className="text-4xl font-bold" style={{ color: BAND_COLOR[pred.risk_band] }}>
              {view === "prob"
                ? `${(pred.prob_peg_6m.value * 100).toFixed(0)}%`
                : `${pred.expected_time_to_peg_months.median.toFixed(1)} mesos`}
            </span>
            <div className="text-sm text-gray-600">
              {view === "prob"
                ? `IC 95%: ${(pred.prob_peg_6m.ci_low * 100).toFixed(0)}–${(pred.prob_peg_6m.ci_high * 100).toFixed(0)}% · banda ${pred.risk_band}`
                : `IC: ${pred.expected_time_to_peg_months.ci_low.toFixed(1)}–${pred.expected_time_to_peg_months.ci_high.toFixed(1)} mesos`}
              <br />Confiança: <b>{pred.confidence.level}</b>
              {pred.confidence.reasons.length > 0 && ` (${pred.confidence.reasons.join("; ")})`}
              <br />Model: {pred.model_version} · landmark {summary.latest_prediction_at}
            </div>
          </div>
          <p className="mt-3 text-gray-800 bg-gray-50 rounded p-3">{pred.explanation}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button onClick={recalc} className="px-3 py-1 bg-gray-200 rounded hover:bg-gray-300">Recalcular ara</button>
            <button onClick={() => setFbOpen(!fbOpen)} className="px-3 py-1 bg-orange-100 text-orange-800 rounded hover:bg-orange-200">
              La predicció és errònia
            </button>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
            <span className="text-gray-600">What-if:</span>
            <span>i si la FVC caigués un</span>
            <input type="number" value={simFvcDrop} onChange={(e) => setSimFvcDrop(e.target.value)}
                   className="w-16 border rounded px-2 py-1" /> %?
            <button onClick={whatIf} className="px-3 py-1 bg-indigo-100 text-indigo-800 rounded hover:bg-indigo-200">
              Simular
            </button>
            {sim && (
              <span className="text-indigo-800 font-semibold">
                SIMULACIÓ ({sim.text}): {(sim.prob! * 100).toFixed(0)}% · {sim.band}
              </span>
            )}
          </div>
          {fbOpen && (
            <form onSubmit={submitFeedback} className="mt-4 bg-orange-50 border border-orange-200 rounded p-4 space-y-2">
              <div className="flex gap-2 flex-wrap">
                <select value={fb.error_type} onChange={(e) => setFb({ ...fb, error_type: e.target.value })}
                        className="border rounded px-2 py-1">
                  {ERROR_TYPES.map((t) => <option key={t}>{t}</option>)}
                </select>
                <select value={fb.severity} onChange={(e) => setFb({ ...fb, severity: e.target.value })}
                        className="border rounded px-2 py-1">
                  <option value="lleu">error lleu</option>
                  <option value="greu">error greu (revisar model)</option>
                </select>
                <input value={fb.corrected} onChange={(e) => setFb({ ...fb, corrected: e.target.value })}
                       placeholder="Valor corregit (opcional)" className="border rounded px-2 py-1 flex-1" />
              </div>
              <textarea value={fb.reason} onChange={(e) => setFb({ ...fb, reason: e.target.value })}
                        placeholder="Raó (opcional)" className="w-full border rounded px-2 py-1" rows={2} />
              <button className="bg-orange-600 text-white px-3 py-1 rounded hover:bg-orange-700">Enviar feedback</button>
              {fbMsg && <p className="text-green-700 text-sm">{fbMsg}</p>}
            </form>
          )}
        </section>
      )}

      {/* Gràfics (punt 3.3) */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold mb-2">Corba de risc (prediccions)</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={preds.filter((p) => p.prob_peg_6m).map((p) => ({
              date: p.landmark_date, prob: Number((p.prob_peg_6m!.value * 100).toFixed(1)),
            }))}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" fontSize={12} />
              <YAxis unit="%" domain={[0, 100]} fontSize={12} />
              <Tooltip />
              <Line type="monotone" dataKey="prob" stroke="#2563eb" dot />
            </LineChart>
          </ResponsiveContainer>
        </section>

        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold mb-2">Evolució bulbar / FVC% / pes</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" fontSize={12} />
              <YAxis yAxisId="l" fontSize={12} />
              <YAxis yAxisId="r" orientation="right" fontSize={12} />
              <Tooltip />
              <Line yAxisId="l" type="monotone" dataKey="bulbar" stroke="#7c3aed" name="Bulbar" dot />
              <Line yAxisId="r" type="monotone" dataKey="fvc_pct" stroke="#dc2626" name="FVC%" dot />
              <Line yAxisId="r" type="monotone" dataKey="weight_kg" stroke="#059669" name="Pes kg" dot />
            </LineChart>
          </ResponsiveContainer>
        </section>

        <section className="bg-white shadow rounded-lg p-4 md:col-span-2">
          <h2 className="font-semibold mb-2">Contribucions de features</h2>
          <ResponsiveContainer width="100%" height={Math.max(160, (pred?.feature_contributions.length ?? 0) * 28)}>
            <BarChart data={(pred?.feature_contributions ?? []).map((f) => ({
              feature: f.feature, contribution: Number(f.contribution), value: f.value,
            }))} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis type="number" fontSize={12} />
              <YAxis type="category" dataKey="feature" width={140} fontSize={12} />
              <Tooltip content={<ContribTooltip />} />
              <Bar dataKey="contribution">
                {(pred?.feature_contributions ?? []).map((f, i) => (
                  <Cell key={i} fill={Number(f.contribution) >= 0 ? "#dc2626" : "#16a34a"} />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </section>
      </div>
    </main>
  );
}
