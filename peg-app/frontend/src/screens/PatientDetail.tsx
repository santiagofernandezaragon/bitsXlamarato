import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis, CartesianGrid, Bar, BarChart, Cell, Legend } from "recharts";
import {
  apiClient, type ChartPoint, type FeatureContribution, type Patient, type PredictionRow, type PredictResponse,
  type Summary,
} from "../api";
import Modal from "../components/Modal";
import PatientAccountForm from "../components/PatientAccountForm";

const BAND_COLOR: Record<string, string> = { low: "#16a34a", medium: "#ca8a04", high: "#dc2626" };
const BAND_TEXT: Record<string, string> = { low: "per sota de la mitjana", medium: "fins al doble de la mitjana", high: "el doble de la mitjana o més" };
const WINDOW_STYLE: Record<string, { color: string; bg: string; text: string }> = {
  oberta: { color: "#16a34a", bg: "bg-green-50 border-green-300", text: "Finestra de gastrostomia oberta" },
  "tancant-se": { color: "#ca8a04", bg: "bg-yellow-50 border-yellow-300", text: "La finestra s'està tancant" },
  "risc elevat": { color: "#dc2626", bg: "bg-red-50 border-red-300", text: "Risc elevat: no endarrerir la decisió" },
};
const ERROR_TYPES = ["sobreprediccio", "infraprediccio", "moment_equivocat", "dades_incorrectes"];
const pct = (x: number) => `${(x * 100).toFixed(0)}%`;

/** Valor llegible de la variable (les binàries diuen el que són). */
function shownValue(f: { feature: string; value: number }) {
  if (f.feature === "sex_male") return f.value >= 0.5 ? "home" : "dona";
  if (f.feature === "bulbar_onset") return f.value >= 0.5 ? "sí" : "no";
  return Number.isInteger(f.value) ? String(f.value) : f.value.toFixed(1);
}

type ContribBar = { name: string; contribution: number; value: string; imputed: boolean };
const toBars = (fcs: FeatureContribution[] | undefined, scale: number): ContribBar[] =>
  (fcs ?? []).map((f) => ({
    name: (f.label ?? f.feature) + (f.imputed ? " (sense dada)" : ""),
    contribution: Number((Number(f.contribution) * scale).toFixed(scale === 100 ? 1 : 3)),
    value: f.imputed ? "mitjana de la població" : shownValue(f), imputed: !!f.imputed,
  }));

function ContribTooltip({ active, payload, unit }: { active?: boolean; unit: string; payload?: { payload: ContribBar }[] }) {
  if (!active || !payload?.length) return null;
  const f = payload[0].payload;
  return (
    <div className="bg-white border rounded shadow px-2 py-1 text-sm">
      <b>{f.name}</b> · valor {f.value} · {f.contribution >= 0 ? "+" : ""}{f.contribution} {unit}
    </div>
  );
}

function ContribChart({ bars, colorPos, colorNeg, unit }: { bars: ContribBar[]; colorPos: string; colorNeg: string; unit: string }) {
  return (
    <ResponsiveContainer width="100%" height={Math.max(160, bars.length * 30)}>
      <BarChart data={bars} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid strokeDasharray="3 3" />
        <XAxis type="number" fontSize={12} />
        <YAxis type="category" dataKey="name" width={210} fontSize={12} />
        <Tooltip content={<ContribTooltip unit={unit} />} />
        <Bar dataKey="contribution">
          {bars.map((b, i) => <Cell key={i} fill={b.contribution >= 0 ? colorPos : colorNeg} fillOpacity={b.imputed ? 0.35 : 1} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Dates clíniques i alçada: el model les necessita (temps des de l'inici, PEG/VNI ja fetes). */
function ClinicalDataForm({ patient, onSaved }: { patient: Patient; onSaved: () => void }) {
  const [f, setF] = useState({
    onset_date: patient.onset_date ?? "", diagnosis_date: patient.diagnosis_date ?? "",
    peg_date: patient.peg_date ?? "", niv_date: patient.niv_date ?? "",
    height_cm: patient.height_cm != null ? String(patient.height_cm) : "",
  });
  const [msg, setMsg] = useState("");
  async function save(e: FormEvent) {
    e.preventDefault();
    setMsg("");
    try {
      const r = await apiClient.updatePatient(patient.id, {
        onset_date: f.onset_date || null, diagnosis_date: f.diagnosis_date || null,
        peg_date: f.peg_date || null, niv_date: f.niv_date || null,
        height_cm: f.height_cm ? Number(f.height_cm) : null,
      });
      setMsg(r.prediction ? "Desat i predicció recalculada." : "Desat.");
      onSaved();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Error");
    }
  }
  const date = (k: keyof typeof f, label: string) => (
    <label className="block text-sm"><span className="text-gray-700">{label}</span>
      <input type="date" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}
             className="w-full border rounded px-2 py-1" /></label>
  );
  return (
    <form onSubmit={save} className="grid gap-3 sm:grid-cols-5 items-end">
      {date("onset_date", "Inici de símptomes")}
      {date("diagnosis_date", "Diagnòstic")}
      {date("peg_date", "PEG feta")}
      {date("niv_date", "VNI iniciada")}
      <label className="block text-sm"><span className="text-gray-700">Alçada (cm)</span>
        <input type="number" value={f.height_cm} onChange={(e) => setF({ ...f, height_cm: e.target.value })}
               className="w-full border rounded px-2 py-1" /></label>
      <div className="sm:col-span-5 flex items-center gap-3">
        <button className="px-3 py-1 bg-gray-200 rounded hover:bg-gray-300">Desar</button>
        {msg && <span className="text-sm text-blue-700">{msg}</span>}
      </div>
    </form>
  );
}

function Prediction({ pred, view }: { pred: PredictResponse; view: "prob" | "time" }) {
  const c = pred.competing;
  const base = c?.base_risk ?? {};
  const ci = pred.prob_peg_6m.ci_low != null && pred.prob_peg_6m.ci_high != null
    ? `IC 95%: ${pct(pred.prob_peg_6m.ci_low)}–${pct(pred.prob_peg_6m.ci_high)}`
    : "el model no calcula interval de confiança";
  if (view === "prob") {
    return (
      <div className="flex flex-wrap items-center gap-4">
        <span className="text-4xl font-bold" style={{ color: BAND_COLOR[pred.risk_band] }}>
          {pct(pred.prob_peg_6m.value)}
        </span>
        <div className="text-sm text-gray-600">
          {c ? "Probabilitat que la PEG sigui el primer esdeveniment en 6 mesos" : "Probabilitat de PEG en 6 mesos"}
          {base.peg != null && <> · mitjana de la població {pct(base.peg)} ({BAND_TEXT[pred.risk_band]})</>}
          <br />{ci}
        </div>
      </div>
    );
  }
  if (pred.time_band) {
    return (
      <div>
        <p className="text-2xl font-bold text-gray-800">PEG: {pred.time_band}</p>
        <table className="mt-2 text-sm">
          <thead><tr className="text-gray-500"><th className="pr-4 text-left">Primer esdeveniment en…</th>
            <th className="pr-4">PEG</th><th className="pr-4">VNI</th><th className="pr-4">Mort</th><th>Cap</th></tr></thead>
          <tbody>
            {(pred.horizons ?? []).map((h) => (
              <tr key={h.horizon_months}><td className="pr-4">{h.horizon_months} mesos</td>
                <td className="pr-4 text-center">{pct(h.p_peg_first)}</td><td className="pr-4 text-center">{pct(h.p_niv_first)}</td>
                <td className="pr-4 text-center">{pct(h.p_death_first)}</td><td className="text-center">{pct(h.p_none)}</td></tr>
            ))}
          </tbody>
        </table>
        <p className="text-xs text-gray-500 mt-1">
          El model no estima una mediana de temps: només diu què és més probable que arribi primer dins l'horitzó.
        </p>
      </div>
    );
  }
  const t = pred.expected_time_to_peg_months;
  return t ? (
    <div className="flex items-center gap-4">
      <span className="text-4xl font-bold" style={{ color: BAND_COLOR[pred.risk_band] }}>{t.median.toFixed(1)} mesos</span>
      <span className="text-sm text-gray-600">IC: {t.ci_low.toFixed(1)}–{t.ci_high.toFixed(1)} mesos</span>
    </div>
  ) : <p className="text-gray-600">Aquest model no dona temps estimat.</p>;
}

export default function PatientDetail() {
  const { id } = useParams();
  const pid = Number(id);
  const [summary, setSummary] = useState<Summary | null>(null);
  const [series, setSeries] = useState<ChartPoint[]>([]);
  const [preds, setPreds] = useState<PredictionRow[]>([]);
  const [view, setView] = useState<"prob" | "time">("prob");
  const [error, setError] = useState("");
  const [sim, setSim] = useState<{ pred: PredictResponse; text: string } | null>(null);
  const [simFvcDrop, setSimFvcDrop] = useState("10");
  const [fbOpen, setFbOpen] = useState(false);
  const [fb, setFb] = useState({ error_type: ERROR_TYPES[0], severity: "lleu", corrected: "", reason: "" });
  const [fbMsg, setFbMsg] = useState("");
  const [showDates, setShowDates] = useState(false);
  const [showAccount, setShowAccount] = useState(false);
  const [accountMsg, setAccountMsg] = useState("");

  const load = () =>
    Promise.all([apiClient.summary(pid), apiClient.charts(pid), apiClient.predictions(pid)])
      .then(([s, c, p]) => { setSummary(s); setSeries(c.series); setPreds(p); })
      .catch((e) => setError(e.message));

  useEffect(() => { setError(""); load(); }, [pid]);

  async function unlink() {
    if (!window.confirm(`L'usuari ${summary?.account_username} deixarà de veure aquesta fitxa. Continuar?`)) return;
    try {
      const r = await apiClient.unlinkPatientAccount(pid);
      setAccountMsg(`L'usuari ${r.username} ja no està connectat a aquesta fitxa.`);
      load();
    } catch (e) {
      setAccountMsg(e instanceof Error ? e.message : "Error");
    }
  }

  async function recalc() {
    setSim(null);
    await apiClient.recalculate(pid);
    load();
  }

  async function whatIf() {
    const cur = series.filter((s) => s.fvc_pct != null).pop()?.fvc_pct;
    const fvcSim = cur != null ? Number((cur * (1 - Number(simFvcDrop) / 100)).toFixed(1)) : undefined;
    const r = await apiClient.recalculate(pid, { fvc_pct: fvcSim });
    setSim(r.prediction ? { pred: r.prediction, text: `FVC ${cur?.toFixed(0)}% → ${fvcSim}%` } : null);
  }

  async function submitFeedback(e: FormEvent) {
    e.preventDefault();
    if (summary?.latest_prediction_db_id == null) return;
    await apiClient.createFeedback(summary.latest_prediction_db_id, {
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
  const pt = summary.patient;
  const c = pred?.competing;
  const w = pred?.window ? WINDOW_STYLE[pred.window.label] : null;
  const realModel = !!c;          // contribucions en tant per u (model real) o arbitràries (mock)
  const missingDates = !pt.onset_date;

  return (
    <main className="max-w-5xl mx-auto p-4 sm:p-8 space-y-6">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">{pt.code}</h1>
          <p className="text-sm text-gray-600">
            {pt.age ?? "?"} anys · {pt.sex ?? "?"} · inici {pt.onset_site ?? "?"}
            {pt.onset_date && <> · símptomes des de {pt.onset_date}</>}
            {pt.peg_date && <> · PEG {pt.peg_date}</>}
            {pt.niv_date && <> · VNI {pt.niv_date}</>}
          </p>
          {summary.account_username && (
            <p className="text-sm text-gray-600">Accés del pacient a l'app: usuari <b>{summary.account_username}</b>{" "}
              <button onClick={unlink} className="text-blue-600 hover:underline">Desconnectar</button></p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {!summary.account_username && (
            <button onClick={() => setShowAccount(true)} className="px-4 py-2 border rounded hover:bg-gray-50">
              Donar accés al pacient
            </button>
          )}
          <button onClick={() => setShowDates(!showDates)} className="px-4 py-2 border rounded hover:bg-gray-50">
            Dades clíniques
          </button>
          <Link to={`/patients/${pid}/visit`} className="bg-blue-600 text-white px-4 py-2 rounded hover:bg-blue-700">
            + Visita
          </Link>
          <Link to="/" className="px-4 py-2 border rounded">← Llista</Link>
        </div>
      </header>

      {accountMsg && <p className="text-green-700 bg-green-50 rounded px-3 py-2">{accountMsg}</p>}
      {showAccount && (
        <Modal title={`Donar accés a ${pt.code}`} onClose={() => setShowAccount(false)}>
          <PatientAccountForm patientId={pid} onDone={(u) => {
            setShowAccount(false); setAccountMsg(`Fitxa connectada: el pacient ja pot entrar amb l'usuari ${u}.`); load();
          }} />
        </Modal>
      )}

      {(showDates || missingDates) && (
        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold mb-1">Dades clíniques</h2>
          {missingDates && (
            <p className="text-sm text-amber-700 mb-2">
              Falta la data d'inici de símptomes: el model suposa el valor típic de PRO-ACT i la predicció és menys fiable.
            </p>
          )}
          <ClinicalDataForm patient={pt} onSaved={() => { setShowDates(false); load(); }} />
        </section>
      )}

      {pred?.after_event && (
        <p className="bg-gray-100 border border-gray-300 rounded p-3 text-gray-800">
          Aquest pacient ja té PEG o VNI: la predicció de "quin arriba primer" ja no és aplicable.
        </p>
      )}

      {pred && (
        <section className="bg-white shadow rounded-lg p-6 space-y-4">
          {pred.window && w && (
            <div className={`border rounded-lg p-4 ${w.bg}`}>
              <div className="flex items-center gap-3">
                <span className="inline-block w-5 h-5 rounded-full" style={{ background: w.color }} />
                <span className="text-xl font-bold">{w.text}</span>
                <span className="text-sm text-gray-600">({pred.window.label})</span>
              </div>
              <ul className="mt-2 text-sm list-disc pl-6">
                {pred.window.reasons.map((r) => <li key={r}>{r}</li>)}
              </ul>
            </div>
          )}

          {c && (
            <div>
              <p className="text-sm text-gray-600 mb-2">Primer esdeveniment en els propers {c.horizon_months} mesos (sumen 100%):</p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                {([["PEG", c.p_peg_first, c.base_risk?.peg], ["VNI", c.p_niv_first, c.base_risk?.niv],
                   ["Mort", c.p_death_first, c.base_risk?.death], ["Cap dels tres", c.p_none, undefined]] as const)
                  .map(([name, p, b]) => (
                    <div key={name} className="bg-gray-50 rounded p-2">
                      <div className="text-2xl font-bold">{pct(p)}</div>
                      <div className="text-sm">{name}</div>
                      {b != null && <div className="text-xs text-gray-500">població {pct(b)}</div>}
                    </div>
                  ))}
              </div>
              <p className="text-sm mt-2">
                Si arriben, la VNI vindria abans que la PEG amb probabilitat <b>{pct(c.p_niv_before_peg)}</b>.
              </p>
            </div>
          )}

          <div>
            <div className="flex gap-2 mb-3">
              <button onClick={() => setView("prob")}
                      className={`px-3 py-1 rounded ${view === "prob" ? "bg-blue-600 text-white" : "bg-gray-100"}`}>
                Necessitat (6 mesos)
              </button>
              <button onClick={() => setView("time")}
                      className={`px-3 py-1 rounded ${view === "time" ? "bg-blue-600 text-white" : "bg-gray-100"}`}>
                Temps estimat
              </button>
            </div>
            <Prediction pred={pred} view={view} />
          </div>

          <p className="text-sm text-gray-600">
            Confiança: <b>{pred.confidence.level}</b>
            {pred.confidence.reasons.length > 0 && (
              <ul className="list-disc pl-6">{pred.confidence.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            )}
            Model: {pred.model_version}
            {pred.landmark_visit_date && <> · predicció a partir de la visita del {pred.landmark_visit_date}</>}
            {" "}· amb data del {summary.latest_prediction_at}
          </p>
          <p className="text-gray-800 bg-gray-50 rounded p-3">{pred.explanation}</p>
          <div className="flex flex-wrap gap-2">
            <button onClick={recalc} className="px-3 py-1 bg-gray-200 rounded hover:bg-gray-300">Recalcular ara</button>
            <button onClick={() => setFbOpen(!fbOpen)} className="px-3 py-1 bg-orange-100 text-orange-800 rounded hover:bg-orange-200">
              La predicció és errònia
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-gray-600">What-if:</span>
            <span>i si la FVC caigués un</span>
            <input type="number" value={simFvcDrop} onChange={(e) => setSimFvcDrop(e.target.value)}
                   className="w-16 border rounded px-2 py-1" /> %?
            <button onClick={whatIf} className="px-3 py-1 bg-indigo-100 text-indigo-800 rounded hover:bg-indigo-200">
              Simular
            </button>
            {sim && (
              <span className="text-indigo-800 font-semibold">
                SIMULACIÓ ({sim.text}): {sim.pred.window ? `semàfor ${sim.pred.window.label} · ` : ""}
                PEG {pct(sim.pred.prob_peg_6m.value)}
                {sim.pred.competing && <> · VNI {pct(sim.pred.competing.p_niv_first)}</>}
              </span>
            )}
          </div>
          {fbOpen && (
            <form onSubmit={submitFeedback} className="bg-orange-50 border border-orange-200 rounded p-4 space-y-2">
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
            </form>
          )}
          {fbMsg && <p className="text-green-700 text-sm">{fbMsg}</p>}
        </section>
      )}

      {/* Gràfics (punt 3.3) */}
      <div className="grid gap-6 md:grid-cols-2">
        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold mb-2">Corba de risc (primer esdeveniment en 6 mesos)</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={preds.filter((p) => p.prob_peg_6m).map((p) => ({
              date: p.landmark_date, peg: Number((p.prob_peg_6m!.value * 100).toFixed(1)),
              vni: p.competing ? Number((p.competing.p_niv_first * 100).toFixed(1)) : undefined,
            }))}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" fontSize={12} />
              <YAxis unit="%" domain={[0, 100]} fontSize={12} />
              <Tooltip />
              <Legend />
              <Line type="monotone" dataKey="peg" name="PEG" stroke="#7c3aed" dot />
              <Line type="monotone" dataKey="vni" name="VNI" stroke="#2563eb" dot />
            </LineChart>
          </ResponsiveContainer>
        </section>

        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold mb-2">Evolució bulbar / respiratòria / FVC% / pes</h2>
          <ResponsiveContainer width="100%" height={220}>
            <LineChart data={series}>
              <CartesianGrid strokeDasharray="3 3" />
              <XAxis dataKey="date" fontSize={12} />
              <YAxis yAxisId="l" domain={[0, 12]} fontSize={12} />
              <YAxis yAxisId="r" orientation="right" fontSize={12} />
              <Tooltip />
              <Legend />
              <Line yAxisId="l" type="monotone" dataKey="bulbar" stroke="#7c3aed" name="Bulbar (0–12)" dot connectNulls />
              <Line yAxisId="l" type="monotone" dataKey="respiratory" stroke="#2563eb" name="Respiratòria (0–12)" dot connectNulls />
              <Line yAxisId="r" type="monotone" dataKey="fvc_pct" stroke="#dc2626" name="FVC%" dot connectNulls />
              <Line yAxisId="r" type="monotone" dataKey="weight_kg" stroke="#059669" name="Pes kg" dot connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </section>

        <section className="bg-white shadow rounded-lg p-4">
          <h2 className="font-semibold">Què mou el risc de PEG</h2>
          <p className="text-xs text-gray-500 mb-2">
            {realModel
              ? "Punts de probabilitat que guanya (vermell) o perd (verd) la PEG com a primer esdeveniment pel valor d'aquest pacient, comparat amb tenir el valor típic de la població."
              : "Contribució de cada variable al risc (vermell puja, verd baixa)."}
          </p>
          <ContribChart bars={toBars(pred?.feature_contributions, realModel ? 100 : 1)}
                        colorPos="#dc2626" colorNeg="#16a34a" unit={realModel ? "punts" : ""} />
        </section>

        {(pred?.window_contributions?.length ?? 0) > 0 && (
          <section className="bg-white shadow rounded-lg p-4">
            <h2 className="font-semibold">Què decideix si arriba abans la VNI o la PEG</h2>
            <p className="text-xs text-gray-500 mb-2">
              Blau: empeny cap a VNI primer. Lila: cap a PEG primer. (Pes en escala logit, respecte d'un pacient mitjà.)
            </p>
            <ContribChart bars={toBars(pred?.window_contributions, 1)} colorPos="#2563eb" colorNeg="#7c3aed" unit="logit" />
          </section>
        )}
      </div>
    </main>
  );
}
