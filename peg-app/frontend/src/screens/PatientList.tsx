import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { apiClient, type Patient, type Summary } from "../api";

const BAND_COLOR: Record<string, string> = {
  low: "bg-green-100 text-green-800", medium: "bg-yellow-100 text-yellow-800", high: "bg-red-100 text-red-800",
};

export default function PatientList() {
  const [rows, setRows] = useState<(Patient & { summary?: Summary })[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    apiClient.patients()
      .then(async (ps) => {
        const withSummary = await Promise.all(
          ps.map(async (p) => ({ ...p, summary: await apiClient.summary(p.id).catch(() => undefined) })));
        setRows(withSummary);
      })
      .catch((e) => setError(e.message));
  }, []);

  return (
    <main className="max-w-4xl mx-auto p-4 sm:p-8">
      <header className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Pacients</h1>
        <Link to="/feedback" className="text-blue-600 hover:underline">Feedback pendent</Link>
      </header>
      {error && <p className="text-red-600">{error}</p>}
      <div className="grid gap-4 sm:grid-cols-2">
        {rows.map((p) => {
          const pred = p.summary?.latest_prediction;
          return (
            <Link key={p.id} to={`/patients/${p.id}`}
                  className="bg-white shadow rounded-lg p-4 hover:shadow-md transition block">
              <div className="flex justify-between items-center">
                <span className="font-semibold">{p.code}</span>
                {pred && (
                  <span className={`px-2 py-1 rounded text-sm ${BAND_COLOR[pred.risk_band] ?? "bg-gray-100"}`}>
                    {(pred.prob_peg_6m.value * 100).toFixed(0)}% · {pred.risk_band}
                  </span>
                )}
              </div>
              <p className="text-sm text-gray-600 mt-1">
                {p.age ?? "?"} anys · {p.sex ?? "?"} · inici {p.onset_site ?? "?"}
              </p>
              {p.summary && (
                <p className="text-xs text-gray-500 mt-1">
                  {p.summary.n_visits} visites · {p.summary.n_entries} entrades
                  {p.summary.feedback_pending > 0 && (
                    <span className="ml-2 text-orange-600">⚠ {p.summary.feedback_pending} feedback pendent</span>
                  )}
                </p>
              )}
            </Link>
          );
        })}
      </div>
    </main>
  );
}
