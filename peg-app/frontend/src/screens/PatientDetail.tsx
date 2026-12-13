import { useEffect, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import {
  apiClient, type ChartPoint, type FeatureContribution, type Patient, type PredictionRow, type PredictResponse,
  type Summary,
} from "../api";
import FirstEventBar from "../components/FirstEventBar";
import GraficLinies, { type Serie } from "../components/GraficLinies";
import Modal from "../components/Modal";
import PatientAccountForm from "../components/PatientAccountForm";
import Semafor from "../components/Semafor";
import TaulaDades from "../components/TaulaDades";
import { ERROR_TEXT } from "../feedback";
import { COLOR } from "../theme";
import { useEscala } from "../visualitzacio";

const BAND_TEXT: Record<string, string> = { low: "per sota de la mitjana", medium: "fins al doble de la mitjana", high: "el doble de la mitjana o més" };
const WINDOW_STYLE: Record<string, { bg: string; text: string }> = {
  oberta: { bg: "bg-verd-clar", text: "Finestra de gastrostomia oberta" },
  "tancant-se": { bg: "bg-ambre-clar", text: "La finestra s'està tancant" },
  "risc elevat": { bg: "bg-alarma-clar", text: "Risc elevat: no endarrerir la decisió" },
};
const ERROR_TYPES = Object.keys(ERROR_TEXT);
const CONFIDENCE_TEXT: Record<string, string> = { high: "alta", medium: "mitjana", low: "baixa" };
const SERIES_RISC: Serie[] = [
  { clau: "peg", nom: "PEG", color: COLOR.peg, forma: "cercle" },
  { clau: "vni", nom: "VNI", color: COLOR.vni, forma: "quadrat" },
];
const SERIES_EVOLUCIO: Serie[] = [
  { clau: "bulbar", nom: "Bulbar (0–12)", color: COLOR.peg, forma: "cercle" },
  { clau: "respiratory", nom: "Respiratòria (0–12)", color: COLOR.vni, forma: "quadrat" },
  { clau: "weight_kg", nom: "Pes (kg)", color: COLOR.peg, forma: "cercle", discontinua: true, eixDret: true },
  { clau: "fvc_pct", nom: "FVC (%)", color: COLOR.vni, forma: "quadrat", discontinua: true, eixDret: true },
];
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
    <div className="rounded border border-linia bg-white px-3 py-2 text-sm">
      <b>{f.name}</b>, valor {f.value}: {f.contribution >= 0 ? "+" : ""}{f.contribution} {unit}
    </div>
  );
}

function ContribChart({ titol, bars, colorPos, colorNeg, unit }: { titol: string; bars: ContribBar[]; colorPos: string; colorNeg: string; unit: string }) {
  const escala = useEscala();
  const eix = { fontSize: 13 * escala, stroke: COLOR.eix, tickLine: false };
  return (
    <div>
    <div role="img" aria-label={`Gràfic: ${titol}. Les dades són a la taula de sota.`}>
    <ResponsiveContainer width="100%" height={Math.max(160, bars.length * 34 + 30) * escala}>
      <BarChart data={bars} layout="vertical" margin={{ left: 10 }}>
        <CartesianGrid stroke={COLOR.graella} horizontal={false} />
        <XAxis type="number" height={30 * escala} {...eix} />
        <YAxis type="category" dataKey="name" width={Math.min(190 * escala, window.innerWidth * 0.42)} {...eix} />
        <Tooltip cursor={{ fill: COLOR.fons }} content={<ContribTooltip unit={unit} />} />
        <ReferenceLine x={0} stroke={COLOR.eix} strokeWidth={2} />
        <Bar dataKey="contribution" isAnimationActive={false}>
          {bars.map((b, i) => <Cell key={i} fill={b.contribution >= 0 ? colorPos : colorNeg} fillOpacity={b.imputed ? 0.35 : 1} />)}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
    </div>
    <TaulaDades titol={titol} columnes={["Variable", "Valor", `Contribució${unit ? ` (${unit})` : ""}`]}
                files={bars.map((b) => [b.name, b.value, `${b.contribution > 0 ? "+" : ""}${b.contribution}`])} />
    </div>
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
    <label className="block text-sm"><span className="etiqueta">{label}</span>
      <input type="date" value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}
             className="camp" /></label>
  );
  return (
    <form onSubmit={save} className="grid gap-3 sm:grid-cols-5 items-end">
      {date("onset_date", "Inici de símptomes")}
      {date("diagnosis_date", "Diagnòstic")}
      {date("peg_date", "PEG feta")}
      {date("niv_date", "VNI iniciada")}
      <label className="block text-sm"><span className="etiqueta">Alçada (cm)</span>
        <input type="number" value={f.height_cm} onChange={(e) => setF({ ...f, height_cm: e.target.value })}
               className="camp" /></label>
      <div className="sm:col-span-5 flex items-center gap-3">
        <button className="btn">Desar</button>
        {msg && <span className="text-sm font-semibold">{msg}</span>}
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
        <span className="text-4xl font-bold tracking-tight">
          {pct(pred.prob_peg_6m.value)}
        </span>
        <div className="text-sm text-gris">
          {c ? "Probabilitat que la PEG sigui el primer esdeveniment en 6 mesos" : "Probabilitat de PEG en 6 mesos"}
          {base.peg != null && <>. Mitjana de la població: {pct(base.peg)} ({BAND_TEXT[pred.risk_band]})</>}
          <br />{ci}
        </div>
      </div>
    );
  }
  if (pred.time_band) {
    return (
      <div>
        <p className="text-2xl font-bold">PEG: {pred.time_band}</p>
        <table className="mt-2 text-sm">
          <thead><tr className="text-gris"><th className="pr-4 text-left">Primer esdeveniment en…</th>
            <th className="pr-4">PEG</th><th className="pr-4">VNI</th><th className="pr-4">Mort</th><th>Cap</th></tr></thead>
          <tbody>
            {(pred.horizons ?? []).map((h) => (
              <tr key={h.horizon_months}><td className="pr-4">{h.horizon_months} mesos</td>
                <td className="pr-4 text-center">{pct(h.p_peg_first)}</td><td className="pr-4 text-center">{pct(h.p_niv_first)}</td>
                <td className="pr-4 text-center">{pct(h.p_death_first)}</td><td className="text-center">{pct(h.p_none)}</td></tr>
            ))}
          </tbody>
        </table>
        <p className="text-sm text-gris mt-1">
          El model no estima una mediana de temps: només diu què és més probable que arribi primer dins l'horitzó.
        </p>
      </div>
    );
  }
  const t = pred.expected_time_to_peg_months;
  return t ? (
    <div className="flex items-center gap-4">
      <span className="text-4xl font-bold tracking-tight">{t.median.toFixed(1)} mesos</span>
      <span className="text-sm text-gris">IC: {t.ci_low.toFixed(1)}–{t.ci_high.toFixed(1)} mesos</span>
    </div>
  ) : <p className="text-gris">Aquest model no dona temps estimat.</p>;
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

  if (error) return <main className="p-8"><p role="alert" className="avis-error">{error}</p></main>;
  if (!summary) return <main className="p-8">Carregant…</main>;
  const pred = summary.latest_prediction;
  const pt = summary.patient;
  const c = pred?.competing;
  const w = pred?.window ? WINDOW_STYLE[pred.window.label] : null;
  const realModel = !!c;          // contribucions en tant per u (model real) o arbitràries (mock)
  const missingDates = !pt.onset_date;

  return (
    <main className="mx-auto max-w-6xl space-y-10 px-4 py-8 sm:px-8 sm:py-10">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="mb-2"><Link to="/" className="enllac">Tots els pacients</Link></p>
          <h1>{pt.code}</h1>
          <p className="text-sm text-gris">
            {pt.age ?? "?"} anys, {pt.sex ?? "?"}, inici {pt.onset_site ?? "?"}
            {pt.onset_date && <>, símptomes des de {pt.onset_date}</>}
            {pt.peg_date && <>, PEG {pt.peg_date}</>}
            {pt.niv_date && <>, VNI {pt.niv_date}</>}
          </p>
          {summary.account_username && (
            <p className="text-sm text-gris">Accés del pacient a l'app: usuari <b>{summary.account_username}</b>{" "}
              <button onClick={unlink} className="enllac">Desconnectar</button></p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {!summary.account_username && (
            <button onClick={() => setShowAccount(true)} className="btn">
              Donar accés al pacient
            </button>
          )}
          <button onClick={() => setShowDates(!showDates)} aria-expanded={showDates} className="btn">
            Dades clíniques
          </button>
          <Link to={`/patients/${pid}/visit`} className="btn-primary">
            Nova visita
          </Link>
        </div>
      </header>

      {accountMsg && <p role="status" className="avis-ok">{accountMsg}</p>}
      {showAccount && (
        <Modal title={`Donar accés a ${pt.code}`} onClose={() => setShowAccount(false)}>
          <PatientAccountForm patientId={pid} onDone={(u) => {
            setShowAccount(false); setAccountMsg(`Fitxa connectada: el pacient ja pot entrar amb l'usuari ${u}.`); load();
          }} />
        </Modal>
      )}

      {(showDates || missingDates) && (
        <section className="rounded-lg bg-boira p-5">
          <h2 className="mb-2">Dades clíniques</h2>
          {missingDates && (
            <p className="mb-4 font-semibold text-ambre-fosc">
              Falta la data d'inici de símptomes: el model suposa el valor típic de PRO-ACT i la predicció és menys fiable.
            </p>
          )}
          <ClinicalDataForm patient={pt} onSaved={() => { setShowDates(false); load(); }} />
        </section>
      )}

      {pred?.after_event && (
        <p className="rounded bg-boira p-4 font-semibold">
          Aquest pacient ja té PEG o VNI: la predicció de "quin arriba primer" ja no és aplicable.
        </p>
      )}

      {pred && (
        <section className="space-y-10">
          {pred.window && w && (
            <div className={`flex items-start gap-5 rounded-lg p-5 ${w.bg}`}>
              <Semafor estat={pred.window.label} gran />
              <div>
                <h2 className="text-2xl">{w.text}</h2>
                <ul className="mt-2 list-disc space-y-1 pl-5">
                  {pred.window.reasons.map((r) => <li key={r}>{r}</li>)}
                </ul>
              </div>
            </div>
          )}

          {c && (
            <div>
              <h2 className="text-2xl">Què arribarà primer en els propers {c.horizon_months} mesos</h2>
              <p className="mb-4 text-gris">Els quatre casos sumen 100%.</p>
              <FirstEventBar c={c} gran />
              <p className="mt-5">
                Si arriben, la VNI vindria abans que la PEG amb probabilitat <b>{pct(c.p_niv_before_peg)}</b>.
              </p>
            </div>
          )}

          <div>
            <div className="mb-4 inline-flex rounded border border-carmi p-0.5">
              <button onClick={() => setView("prob")} aria-pressed={view === "prob"}
                      className={`rounded-sm px-4 py-1.5 font-semibold ${view === "prob" ? "bg-carmi text-white" : "text-carmi hover:bg-carmi-clar"}`}>
                Necessitat (6 mesos)
              </button>
              <button onClick={() => setView("time")} aria-pressed={view === "time"}
                      className={`rounded-sm px-4 py-1.5 font-semibold ${view === "time" ? "bg-carmi text-white" : "text-carmi hover:bg-carmi-clar"}`}>
                Temps estimat
              </button>
            </div>
            <Prediction pred={pred} view={view} />
          </div>

          <p className="max-w-prose text-lg">{pred.explanation}</p>
          <div className="max-w-prose text-sm text-gris">
            <p>Confiança: <b>{CONFIDENCE_TEXT[pred.confidence.level] ?? pred.confidence.level}</b></p>
            {pred.confidence.reasons.length > 0 && (
              <ul className="list-disc pl-6">{pred.confidence.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
            )}
            Model: {pred.model_version}
            {pred.landmark_visit_date && <>, predicció a partir de la visita del {pred.landmark_visit_date}</>}
            {" "}amb data del {summary.latest_prediction_at}
          </div>
          <div className="flex flex-wrap gap-2">
            <button onClick={recalc} className="btn">Recalcular ara</button>
            <button onClick={() => setFbOpen(!fbOpen)} aria-expanded={fbOpen} className="btn">
              La predicció és errònia
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-3 rounded-lg bg-boira p-5">
            <span className="font-semibold">I si la FVC caigués un</span>
            <input type="number" value={simFvcDrop} onChange={(e) => setSimFvcDrop(e.target.value)}
                   aria-label="Caiguda de la FVC en percentatge" className="camp !w-20" /> %?
            <button onClick={whatIf} className="btn">
              Simular
            </button>
            {sim && (
              <span role="status" className="w-full font-semibold">
                Simulació ({sim.text}): {sim.pred.window ? `semàfor ${sim.pred.window.label}, ` : ""}
                PEG {pct(sim.pred.prob_peg_6m.value)}
                {sim.pred.competing && <>, VNI {pct(sim.pred.competing.p_niv_first)}</>}
              </span>
            )}
          </div>
          {fbOpen && (
            <form onSubmit={submitFeedback} className="space-y-3 rounded-lg bg-boira p-5">
              <div className="flex gap-2 flex-wrap">
                <select aria-label="Tipus d'error" value={fb.error_type} onChange={(e) => setFb({ ...fb, error_type: e.target.value })}
                        className="camp sm:!w-auto">
                  {ERROR_TYPES.map((t) => <option key={t} value={t}>{ERROR_TEXT[t]}</option>)}
                </select>
                <select aria-label="Gravetat" value={fb.severity} onChange={(e) => setFb({ ...fb, severity: e.target.value })}
                        className="camp sm:!w-auto">
                  <option value="lleu">error lleu</option>
                  <option value="greu">error greu (revisar model)</option>
                </select>
                <input value={fb.corrected} onChange={(e) => setFb({ ...fb, corrected: e.target.value })}
                       aria-label="Valor corregit (opcional)" placeholder="Valor corregit (opcional)" className="camp sm:!w-auto sm:flex-1" />
              </div>
              <textarea value={fb.reason} onChange={(e) => setFb({ ...fb, reason: e.target.value })}
                        aria-label="Raó (opcional)" placeholder="Raó (opcional)" className="camp" rows={2} />
              <button className="btn-primary">Enviar feedback</button>
            </form>
          )}
          {fbMsg && <p role="status" className="avis-ok">{fbMsg}</p>}
        </section>
      )}

      {/* Gràfics (punt 3.3) */}
      <div className="grid gap-x-12 gap-y-10 border-t border-linia pt-10 lg:grid-cols-2">
        <section>
          <h2 className="mb-4">Corba de risc (primer esdeveniment en 6 mesos)</h2>
          <GraficLinies titol="Corba de risc" unitat="%" domini={[0, 100]} series={SERIES_RISC}
                        dades={preds.filter((p) => p.prob_peg_6m).map((p) => ({
                          date: p.landmark_date, peg: Number((p.prob_peg_6m!.value * 100).toFixed(1)),
                          vni: p.competing ? Number((p.competing.p_niv_first * 100).toFixed(1)) : undefined,
                        }))} />
        </section>

        <section>
          <h2>Evolució del pacient</h2>
          <p className="mb-4 text-sm text-gris">Línia contínua: escala de l'esquerra. Línia discontínua: escala de la dreta.</p>
          <GraficLinies titol="Evolució del pacient" domini={[0, 12]} dominiDret={[0, 120]} series={SERIES_EVOLUCIO}
                        dades={series.map((p) => ({ ...p }))} />
        </section>

        <section>
          <h2>Què mou el risc de PEG</h2>
          <p className="text-sm text-gris mb-2">
            {realModel
              ? "Punts de probabilitat que guanya (cap a la dreta, carmí) o perd (cap a l'esquerra, gris) la PEG com a primer esdeveniment pel valor d'aquest pacient, comparat amb tenir el valor típic de la població."
              : "Contribució de cada variable al risc (cap a la dreta puja, cap a l'esquerra baixa)."}
          </p>
          <ContribChart titol="Què mou el risc de PEG" bars={toBars(pred?.feature_contributions, realModel ? 100 : 1)}
                        colorPos={COLOR.peg} colorNeg={COLOR.baixa} unit={realModel ? "punts" : ""} />
        </section>

        {(pred?.window_contributions?.length ?? 0) > 0 && (
          <section>
            <h2>Què decideix si arriba abans la VNI o la PEG</h2>
            <p className="text-sm text-gris mb-2">
              Cap a la dreta (blau): empeny cap a VNI primer. Cap a l'esquerra (carmí): cap a PEG primer. (Pes en escala logit, respecte d'un pacient mitjà.)
            </p>
            <ContribChart titol="Què decideix si arriba abans la VNI o la PEG" bars={toBars(pred?.window_contributions, 1)} colorPos={COLOR.vni} colorNeg={COLOR.peg} unit="logit" />
          </section>
        )}
      </div>
    </main>
  );
}
