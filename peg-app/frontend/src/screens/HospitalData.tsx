import { useState, type FormEvent } from "react";
import { Link, Navigate } from "react-router-dom";
import { apiClient, type HospitalReport, type HospitalScores, type Metric } from "../api";
import { useAuth } from "../auth";

/** Variables del model (noms del backend, ela.ingest.STANDARD) i si són imprescindibles. */
const VARIABLES: [string, string, boolean][] = [
  ["subject_id", "Identificador del pacient", true], ["visit_date", "Data de la visita", true],
  ["q1_speech", "1. Parla", true], ["q2_salivation", "2. Salivació", true], ["q3_swallowing", "3. Deglució", true],
  ["q4_handwriting", "4. Escriptura", true], ["q5_cutting", "5a. Tallar menjar", true], ["q5b", "5b. Tallar menjar amb gastrostomia", false],
  ["q6_dressing", "6. Vestir-se i higiene", true], ["q7_turning", "7. Girar-se al llit", true], ["q8_walking", "8. Caminar", true],
  ["q9_stairs", "9. Pujar escales", true], ["q10_dyspnea", "10. Dispnea", true], ["q11_orthopnea", "11. Ortopnea", true],
  ["q12_resp_insufficiency", "12. Insuficiència respiratòria", true],
  ["onset_date", "Inici de símptomes", false], ["diagnosis_date", "Data de diagnòstic", false], ["fvc_pct", "FVC (%)", false],
  ["weight_kg", "Pes", false], ["height_cm", "Alçada", false], ["age", "Edat", false], ["sex", "Sexe", false],
  ["site_of_onset", "Lloc d'inici", false], ["peg_date", "Data de PEG", false], ["niv_date", "Data de VNI", false],
  ["death_date", "Data de mort", false],
];
const NAME = Object.fromEntries(VARIABLES.map(([v, name]) => [v, name]));
const IGNORE = "ignorar";

const METRICS: { label: string; event: keyof HospitalScores; key: "auc" | "cal_slope" | "cal_intercept"; ideal: string }[] = [
  { label: "Encerta si la PEG arriba primer (AUC)", event: "peg", key: "auc", ideal: "1" },
  { label: "Encerta si la VNI arriba primer (AUC)", event: "niv", key: "auc", ideal: "1" },
  { label: "Encerta quina de les dues va abans (AUC)", event: "niv_before_peg", key: "auc", ideal: "1" },
  { label: "Calibratge PEG, pendent", event: "peg", key: "cal_slope", ideal: "1" },
  { label: "Calibratge PEG, intercept", event: "peg", key: "cal_intercept", ideal: "0" },
  { label: "Calibratge VNI, pendent", event: "niv", key: "cal_slope", ideal: "1" },
  { label: "Calibratge VNI, intercept", event: "niv", key: "cal_intercept", ideal: "0" },
];
const num = (x: number) => x.toFixed(2).replace(/^-(0\.00)$/, "$1").replace(".", ",");

function Value({ m }: { m: Metric }) {
  if (!m) return <span className="text-gris">no calculable</span>;
  return <><b>{num(m[0])}</b> <span className="whitespace-nowrap text-sm text-gris">({num(m[1])} a {num(m[2])})</span></>;
}

function Results({ results }: { results: Record<string, HospitalScores> }) {
  const models = Object.keys(results);
  return (
    <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Resultats de la validació">
      <table className="w-full text-left">
        <thead>
          <tr className="border-b-2 border-tinta align-bottom">
            <th scope="col" className="py-2 pr-6">Mesura</th>
            <th scope="col" className="py-2 pr-6">Ideal</th>
            {models.map((m) => <th key={m} scope="col" className="py-2 pr-6">{m}</th>)}
          </tr>
        </thead>
        <tbody>
          {METRICS.map((x) => (
            <tr key={x.label} className="border-b border-linia">
              <th scope="row" className="py-2 pr-6 font-normal">{x.label}</th>
              <td className="py-2 pr-6">{x.ideal}</td>
              {models.map((m) => <td key={m} className="py-2 pr-6"><Value m={results[m][x.event][x.key]} /></td>)}
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-3 max-w-prose text-sm text-gris">
        Entre parèntesis, l'interval de confiança del 95%. Si els intervals de dos models se solapen molt, no es pot dir que un sigui millor.
      </p>
    </div>
  );
}

/** Només admin: comprova el fitxer d'un hospital, hi valida el model i n'entrena un d'ampliat (a part). */
export default function HospitalData() {
  const { role } = useAuth();
  const [file, setFile] = useState<File | null>(null);
  const [changes, setChanges] = useState<Record<string, string>>({});   // columna -> variable triada a mà
  const [applied, setApplied] = useState<Record<string, string>>({});   // canvis que ja té l'informe
  const [report, setReport] = useState<HospitalReport | null>(null);
  const [busy, setBusy] = useState<"" | "check" | "train">("");
  const [error, setError] = useState("");

  if (role !== "admin") return <Navigate to="/" replace />;

  async function run(what: "check" | "train", mapping: Record<string, string>) {
    if (!file) return;
    setBusy(what); setError("");
    try {
      setReport(await (what === "check" ? apiClient.hospitalCheck(file, mapping) : apiClient.hospitalTrain(file, mapping)));
      setApplied(mapping);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    } finally {
      setBusy("");
    }
  }

  function choose(f: File | null) {
    setFile(f); setChanges({}); setApplied({}); setReport(null); setError("");
  }

  async function download() {
    try {
      const url = URL.createObjectURL(await apiClient.hospitalModel());
      const a = Object.assign(document.createElement("a"), { href: url, download: "competing_6m_hospital.joblib" });
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Error");
    }
  }

  const columns = report ? [...report.mapping, ...report.ignored.map((c) => ({ ...c, variable: IGNORE, manual: false }))] : [];
  const pending = JSON.stringify(changes) !== JSON.stringify(applied);
  const trained = report?.trained;

  return (
    <main className="mx-auto max-w-5xl space-y-10 px-4 py-8 sm:px-8 sm:py-10">
      <header>
        <p className="mb-2"><Link to="/" className="enllac">Tots els pacients</Link></p>
        <h1>Dades d'hospital</h1>
        <p className="mt-3 max-w-prose">
          Comprova com funciona el model amb els pacients d'un hospital i entrena'n un d'ampliat amb les seves dades.
          El fitxer es processa i s'esborra: no es desa ni crea cap fitxa de pacient.
        </p>
      </header>

      <form onSubmit={(e: FormEvent) => { e.preventDefault(); run("check", changes); }} className="space-y-4 rounded-lg bg-boira p-5">
        <label className="block">
          <span className="etiqueta !text-base">Fitxer de visites (.csv o .xlsx)</span>
          <input type="file" accept=".csv,.xlsx" required onChange={(e) => choose(e.target.files?.[0] ?? null)}
                 className="camp file:mr-4 file:rounded file:border-0 file:bg-carmi-clar file:px-3 file:py-1.5 file:font-semibold file:text-carmi" />
        </label>
        <p className="max-w-prose text-sm text-gris">
          Una fila per visita, o una fila per pacient amb columnes acabades en _v1, _v2… Noms en català, castellà o anglès.
          Fes servir codis, no noms ni cognoms.
        </p>
        <button className="btn-primary disabled:opacity-60" disabled={!file || !!busy}>
          {busy === "check" ? "Comprovant…" : "Comprovar el fitxer"}
        </button>
      </form>

      {error && <p role="alert" className="avis-error">{error}</p>}

      {report && (
        <section className="space-y-4">
          <h2 className="text-2xl">Columnes reconegudes</h2>
          {report.error
            ? <p role="alert" className="avis-error">{report.error}</p>
            : <p role="status" className="avis-ok">
                {report.n_patients} pacients i {report.n_visits} visites, {report.format === "wide" ? "una fila per pacient" : "una fila per visita"}.
              </p>}
          {report.missing.length > 0 && (
            <p>Falta: <b>{report.missing.map((v) => NAME[v] ?? v).join(", ")}</b>.</p>
          )}
          {report.warnings.length > 0 && (
            <div className="rounded bg-ambre-clar p-4">
              <p className="font-bold">Avisos</p>
              <ul className="mt-1 list-disc space-y-1 pl-5">
                {report.warnings.map((w) => <li key={w}>{w.replace(/\b[a-z0-9]+(_[a-z0-9]+)+\b|\b(sex|age)\b/g, (v) => NAME[v] ?? v)}</li>)}
              </ul>
            </div>
          )}
          {columns.length > 0 && (
            <details open={!report.ok}>
              <summary className="enllac w-fit cursor-pointer py-1">Veure i corregir les {columns.length} columnes</summary>
              <ul className="mt-3 grid gap-x-10 sm:grid-cols-2">
                {columns.map((c) => {
                  const value = changes[c.column] ?? c.variable;
                  return (
                    <li key={c.column} className="border-b border-linia py-2">
                      <label className="grid grid-cols-2 items-center gap-3">
                        <span className="break-words">{c.column}{c.n_columns > 1 && <span className="text-sm text-gris"> ({c.n_columns} visites)</span>}</span>
                        <select value={value} onChange={(e) => setChanges({ ...changes, [c.column]: e.target.value })}
                                className={`camp ${value === IGNORE ? "!text-gris" : "font-semibold"}`}>
                          <option value={IGNORE}>No es fa servir</option>
                          {VARIABLES.map(([v, name, required]) => <option key={v} value={v}>{name}{required ? " *" : ""}</option>)}
                        </select>
                      </label>
                    </li>
                  );
                })}
              </ul>
              <div className="mt-4 flex flex-wrap items-center gap-3">
                <button onClick={() => run("check", changes)} disabled={!pending || !!busy} className="btn disabled:opacity-60">
                  Tornar a comprovar amb aquests canvis
                </button>
                <span className="text-sm text-gris">* imprescindible</span>
              </div>
            </details>
          )}
        </section>
      )}

      {report?.ok && (
        <section className="space-y-4">
          <h2 className="text-2xl">Com va el model amb aquests pacients</h2>
          <p className="max-w-prose">
            {report.n_usable_patients} pacients tenen prou seguiment per comprovar-ho a 6 mesos.
            A {report.outcomes?.peg} els arriba primer la PEG, a {report.outcomes?.niv} la VNI i a {report.outcomes?.death} la mort.
          </p>
          {report.few_events && (
            <p className="rounded bg-ambre-clar p-4 font-semibold text-ambre-fosc">
              Hi ha menys de 10 pacients amb PEG o amb VNI: aquestes xifres no permeten treure conclusions.
            </p>
          )}
          {report.results && Object.keys(report.results).length > 0 && <Results results={report.results} />}

          {trained ? (
            <div className="space-y-3 rounded-lg bg-boira p-5">
              <p role="status" className="text-lg font-bold">Model «{trained.name}» entrenat</p>
              <p className="max-w-prose">
                Cada pacient de l'hospital s'ha avaluat amb un model que no l'havia vist.
                L'app continua fent servir el model de sempre: el nou s'ha desat a part.
              </p>
              <button onClick={download} className="btn">Descarregar el model</button>
            </div>
          ) : (
            <div className="space-y-3 rounded-lg bg-boira p-5">
              <p className="max-w-prose">
                {report.proact_available
                  ? "Entrena un model amb PRO-ACT i aquests pacients, i compara'l amb l'actual. La primera vegada triga un minut o dos."
                  : "Aquest servidor no té les dades de PRO-ACT: el model s'entrenarà només amb els pacients d'aquest fitxer."}
              </p>
              <button onClick={() => run("train", applied)} disabled={!!busy || pending || !report.n_usable_patients}
                      className="btn-primary disabled:opacity-60">
                {busy === "train" ? "Entrenant…" : "Entrenar i comparar"}
              </button>
              {busy === "train" && <p role="status" className="text-sm text-gris">No tanquis aquesta pantalla fins que acabi.</p>}
            </div>
          )}
        </section>
      )}
    </main>
  );
}
