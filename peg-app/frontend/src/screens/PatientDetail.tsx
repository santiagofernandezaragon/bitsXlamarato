import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid, Bar, BarChart, Cell } from "recharts";
import { apiClient, type ChartPoint, type PredictionRow, type Summary } from "../api";

const BAND_COLOR: Record<string, string> = { low: "#16a34a", medium: "#ca8a04", high: "#dc2626" };

export default function PatientDetail() {
  const { id } = useParams();
  const pid = Number(id);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [series, setSeries] = useState<ChartPoint[]>([]);
  const [preds, setPreds] = useState<PredictionRow[]>([]);
  const [view, setView] = useState<"prob" | "time">("prob");
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    Promise.all([apiClient.summary(pid), apiClient.charts(pid), apiClient.predictions(pid)])
      .then(([s, c, p]) => { setSummary(s); setSeries(c.series); setPreds(p); })
      .catch((e) => setError(e.message));
  }, [pid]);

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
              feature: f.feature, contribution: Number(f.contribution),
            }))} layout="vertical">
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis type="number" fontSize={12} />
              <YAxis type="category" dataKey="feature" width={140} fontSize={12} />
              <Tooltip />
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
