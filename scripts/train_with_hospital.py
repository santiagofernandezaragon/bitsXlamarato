"""Entrena el model de riscos competitius (6 mesos, logística) afegint-hi les dades d'un hospital.

Ús:
    python scripts/train_with_hospital.py --hospital visites.csv --data-dir ~/proact_data
    python scripts/train_with_hospital.py --hospital visites.xlsx --mapping map.yaml --data-dir ~/proact_data
    python scripts/train_with_hospital.py --hospital data/demo_hospital/hospital_llarg_es.csv --synthetic

Compara PRO-ACT sol i PRO-ACT + hospital SOBRE ELS PACIENTS DE L'HOSPITAL. El segon model es valida
amb particions per pacient: cada pacient de l'hospital es prediu amb un model que no l'ha vist.

Sortides (no toca mai el model que fa servir l'app, models/proact/):
    models/hospital/competing_6m.joblib    mateix format que llegeix `api.py`
    reports/hospital/                      metrics.json i history.jsonl, només xifres agregades
"""
import argparse
import json
import tempfile
from pathlib import Path

import joblib
import pandas as pd

from ela import history, hospital
from ela.competing import OUTCOMES
from ela.config import MODELS, REPORTS
from ela.hospital import HORIZON, MIN_EVENTS
from ela.ingest import load_hospital
from ela.proact import build_visits


def table(results: dict[str, dict]) -> str:
    ci = lambda x: "n/d" if x is None else f"{x[0]:.3f} [{x[1]:.3f}, {x[2]:.3f}]"
    rows = [("AUC PEG primer", "peg", "auc"), ("AUC VNI primer", "niv", "auc"),
            ("AUC VNI abans que PEG", "niv_before_peg", "auc"),
            ("Calibratge PEG: pendent (ideal 1)", "peg", "cal_slope"),
            ("Calibratge PEG: intercept (ideal 0)", "peg", "cal_intercept"),
            ("Calibratge VNI: pendent (ideal 1)", "niv", "cal_slope"),
            ("Calibratge VNI: intercept (ideal 0)", "niv", "cal_intercept")]
    df = pd.DataFrame({name: [ci(r[e][m]) for _, e, m in rows] for name, r in results.items()},
                      index=[r[0] for r in rows])
    return df.to_string()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--hospital", type=Path, required=True, help="fitxer .csv o .xlsx de l'hospital")
    ap.add_argument("--mapping", type=Path, help="YAML o JSON {columna_meva: variable_estandard}")
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--data-dir", type=Path, help="CSV de PRO-ACT; sense això, només s'entrena amb l'hospital")
    src.add_argument("--synthetic", action="store_true", help="PRO-ACT sintètic, per provar el codi")
    ap.add_argument("--n-synthetic", type=int, default=1500)
    ap.add_argument("--label", help="etiqueta de l'execució a l'historial")
    args = ap.parse_args()
    run = history.new_run("train_with_hospital", args.label)

    print("=== 1 · Dades ===")
    try:
        h = load_hospital(args.hospital.expanduser(), args.mapping)
    except (ValueError, ImportError, FileNotFoundError) as e:
        raise SystemExit(f"ERROR: {e}")
    parts = {"hospital": h}
    base_name = "synthetic" if args.synthetic else "proact"
    if args.synthetic:
        from ela.synthetic import write
        print("⚠ PRO-ACT SINTÈTIC: els resultats només serveixen per provar el codi.")
        with tempfile.TemporaryDirectory() as tmp:
            parts[base_name] = build_visits(write(tmp, n=args.n_synthetic))
    elif args.data_dir:
        parts[base_name] = build_visits(args.data_dir.expanduser())

    data = {}
    for name, v in parts.items():
        d = data[name] = hospital.dataset(v, name)
        print(f"{name}: {len(v)} visites de {v['subject_id'].nunique()} pacients -> "
              f"{len(d)} files útils de {d['subject_id'].nunique()} pacients")
    hosp, proact = data["hospital"], data.get(base_name)
    if hosp.empty:
        raise SystemExit("ERROR: l'hospital no té cap visita útil: cal la data d'inici de símptomes i, després de la "
                         f"visita, {HORIZON} mesos de seguiment o una fita (PEG, VNI o mort).")
    feats = hospital.usable_features(hosp if proact is None else pd.concat([proact, hosp]))

    print(f"\n=== 2 · Validació sobre els pacients de l'hospital ({HORIZON} mesos) ===")
    n_pat = hospital.patients_by_outcome(hosp)
    print(f"Pacients de l'hospital amb: PEG primer {n_pat['peg']}, VNI primer {n_pat['niv']}, "
          f"mort primer {n_pat['death']}")
    title = "PRO-ACT sintètic" if args.synthetic else "PRO-ACT"
    results = {}
    if proact is not None:
        f0 = hospital.usable_features(proact)
        m0, c0, _ = hospital.fit(proact, f0)
        results[f"{title} sol"] = hospital.evaluate(hosp, hospital.predict(m0, c0, hosp[f0]))
    name = f"{title} + hospital" if proact is not None else "Hospital sol"
    try:
        results[name] = hospital.evaluate(hosp, hospital.out_of_fold(hosp, proact, feats))
    except ValueError as e:
        print(f"  {name}: no es pot validar ({e})")
    if results:
        print(table(results))
        print("Entre claudàtors, IC 95 % (bootstrap per pacient). Intercept = risc observat - risc predit.")
    if min(n_pat["peg"], n_pat["niv"]) < MIN_EVENTS:
        print(f"⚠ Menys de {MIN_EVENTS} pacients amb PEG o amb VNI: aquestes xifres no permeten comparar els models.")

    print("\n=== 3 · Model final (totes les dades) ===")
    try:
        bundle, used = hospital.train(hosp, proact, feats, results)
    except ValueError as e:
        raise SystemExit(f"ERROR: {e}. No es desa cap model.")
    sources = bundle["sources"]

    out = MODELS / "hospital" / f"competing_{HORIZON}m.joblib"
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, out)
    reports = REPORTS / "hospital"
    reports.mkdir(parents=True, exist_ok=True)
    report = {"label": args.label, "horizon_months": HORIZON, "patients_by_source": sources, "n_rows": len(used),
              "class_counts": {OUTCOMES[int(c)]: int(n) for c, n in used["target"].value_counts().items()},
              "features": feats, "base_risk": bundle["base_risk"], "validation_on_hospital": results}
    (reports / "metrics.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    run["results"] = [{"analysis": "hospital", "event": e, "horizon": HORIZON, "model": m, "n": len(hosp),
                       "n_patients": hosp["subject_id"].nunique(), "auc": (r["auc"] or [None])[0],
                       "cal_slope": (r["cal_slope"] or [None])[0], "cal_intercept": (r["cal_intercept"] or [None])[0]}
                      for m, res in results.items() for e, r in res.items()]
    history.append(run, reports)
    print(f"Entrenat amb {len(used)} files; pacients per font: {sources}")
    print(f"Model   -> {out}\nInforme -> {reports / 'metrics.json'}")
    print("\nEl model de l'app no ha canviat. Per provar-hi aquest:")
    rel = out.relative_to(MODELS.parent)
    print(f"    MODEL_ARTIFACT_PATH={rel}         (backend executat des de l'arrel del repo)")
    print(f"    MODEL_ARTIFACT_PATH={out}   (des de qualsevol carpeta)")
    print(f"    MODEL_ARTIFACT_PATH=/code/{rel}   (docker: a docker-compose.yml, i tornar a construir)")
    print("  Compte: si el camí no existeix, l'app torna al model de PRO-ACT sense avisar.")
    if args.synthetic:
        print("⚠ Entrenat amb dades SINTÈTIQUES: no el facis servir amb pacients.")


if __name__ == "__main__":
    main()
