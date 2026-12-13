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
import numpy as np
import pandas as pd
from sklearn.base import clone

from ela import history, metrics
from ela.competing import ID, OUTCOMES, _fit, _models, dynamic_first_dataset
from ela.config import MODELS, REPORTS
from ela.evaluation import group_folds
from ela.features import prepare_visits
from ela.ingest import load_hospital
from ela.proact import build_visits

HORIZON = 6
MIN_CLASS = 20            # com competing.run_dynamic: classes amb menys casos, fora de l'entrenament
MIN_EVENTS = 10           # amb menys pacients amb la fita, l'AUC no és interpretable
NOT_FEATURES = {ID, "_t", "target", "weight", "source"}
PEG, NIV = 1, 2


def fit(data: pd.DataFrame, feats: list[str]) -> tuple[object, list[int], pd.DataFrame]:
    """Logística multinomial. Retorna (model, classes, files fetes servir)."""
    counts = data["target"].value_counts()
    used = data[data["target"].isin(counts[counts >= MIN_CLASS].index)]
    classes = sorted(int(c) for c in used["target"].unique())
    if len(classes) < 2:
        raise ValueError(f"cal més d'un desenllaç amb {MIN_CLASS} casos o més per entrenar")
    model = clone(_models()["logistic"])
    _fit(model, used[feats], used["target"].map(classes.index), used["weight"])
    return model, classes, used


def predict(model, classes: list[int], X: pd.DataFrame) -> np.ndarray:
    """Columnes [P(PEG primer), P(VNI primer)]; NaN si el model no té aquella classe."""
    P = model.predict_proba(X)
    return np.column_stack([P[:, classes.index(c)] if c in classes else np.full(len(X), np.nan) for c in (PEG, NIV)])


def out_of_fold(hosp: pd.DataFrame, proact: pd.DataFrame | None, feats: list[str], n_splits: int) -> np.ndarray:
    """Prediccions dels pacients de l'hospital amb PRO-ACT + la RESTA de pacients de l'hospital."""
    P = np.full((len(hosp), 2), np.nan)
    for tr, te in group_folds(hosp["target"], hosp[ID], n_splits):
        train = hosp.iloc[tr] if proact is None else pd.concat([proact, hosp.iloc[tr]])
        assert not set(hosp[ID].iloc[te]) & set(train[ID]), "un pacient és alhora a entrenament i test"
        model, classes, _ = fit(train, feats)
        P[te] = predict(model, classes, hosp.iloc[te][feats])
    return P


def _scores(y, p, groups, w) -> dict:
    """Mètriques amb IC 95 % per bootstrap de pacients; tot None si no es poden calcular."""
    y, p = np.asarray(y, int), np.asarray(p, float)
    if np.isnan(p).any() or len(np.unique(y)) < 2:
        return {"auc": None, "cal_slope": None, "cal_intercept": None}
    r = metrics.patient_bootstrap(y, p, groups, w, n=200)
    return {k: [round(x, 4) for x in r[k]] for k in ("auc", "cal_slope", "cal_intercept")}


def evaluate(hosp: pd.DataFrame, P: np.ndarray) -> dict:
    y, w, g = hosp["target"], hosp["weight"], hosp[ID]
    out = {"peg": _scores(y.eq(PEG), P[:, 0], g, w), "niv": _scores(y.eq(NIV), P[:, 1], g, w)}
    both = y.isin([PEG, NIV]).to_numpy()
    out["niv_before_peg"] = _scores(y[both].eq(NIV), P[both, 1] / P[both].sum(axis=1), g[both], w[both])
    return out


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
    h["subject_id"] = "H_" + h["subject_id"].astype(str)      # que no col·lideixin amb els de PRO-ACT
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
        # La història es calcula dins de cada pacient: preparar cada font per separat és equivalent
        v = prepare_visits(v.assign(subject_id=v["subject_id"].astype(str)))
        data[name] = dynamic_first_dataset(v, HORIZON).assign(source=name)
        d = data[name]
        print(f"{name}: {len(v)} visites de {v[ID].nunique()} pacients -> "
              f"{len(d)} files útils de {d[ID].nunique()} pacients")
    hosp, proact = data["hospital"], data.get(base_name)
    if hosp.empty:
        raise SystemExit("ERROR: l'hospital no té cap visita útil: cal la data d'inici de símptomes i, després de la "
                         f"visita, {HORIZON} mesos de seguiment o una fita (PEG, VNI o mort).")
    full = pd.concat([d for d in (proact, hosp) if d is not None], ignore_index=True)
    # Una variable sense cap valor no pot entrar al model (l'imputador la descartaria)
    feats = [c for c in full.columns if c not in NOT_FEATURES and full[c].notna().any()]

    print(f"\n=== 2 · Validació sobre els pacients de l'hospital ({HORIZON} mesos) ===")
    n_pat = hosp.groupby("target")[ID].nunique()
    print(f"Pacients de l'hospital amb: PEG primer {n_pat.get(PEG, 0)}, VNI primer {n_pat.get(NIV, 0)}, "
          f"mort primer {n_pat.get(3, 0)}")
    title = "PRO-ACT sintètic" if args.synthetic else "PRO-ACT"
    results, n_splits = {}, min(5, hosp[ID].nunique())
    if proact is not None:
        f0 = [c for c in feats if proact[c].notna().any()]
        m0, c0, _ = fit(proact, f0)
        results[f"{title} sol"] = evaluate(hosp, predict(m0, c0, hosp[f0]))
    name = f"{title} + hospital" if proact is not None else "Hospital sol"
    try:
        if n_splits < 2:
            raise ValueError("cal més d'un pacient")
        results[name] = evaluate(hosp, out_of_fold(hosp, proact, feats, n_splits))
    except ValueError as e:
        print(f"  {name}: no es pot validar ({e})")
    if results:
        print(table(results))
        print("Entre claudàtors, IC 95 % (bootstrap per pacient). Intercept = risc observat - risc predit.")
    if min(n_pat.get(PEG, 0), n_pat.get(NIV, 0)) < MIN_EVENTS:
        print(f"⚠ Menys de {MIN_EVENTS} pacients amb PEG o amb VNI: aquestes xifres no permeten comparar els models.")

    print("\n=== 3 · Model final (totes les dades) ===")
    try:
        model, classes, used = fit(full, feats)
    except ValueError as e:
        raise SystemExit(f"ERROR: {e}. No es desa cap model.")
    if not {PEG, NIV} <= set(classes):
        raise SystemExit(f"ERROR: calen {MIN_CLASS} files o més de PEG primer i de VNI primer. No es desa cap model.")
    share = lambda k: float(np.average(used["target"] == k, weights=used["weight"]))
    base_risk = {"peg": share(1) + share(4) / 2, "niv": share(2) + share(4) / 2, "death": share(3)}
    sources = {k: int(n) for k, n in used.groupby("source")[ID].nunique().items()}

    out = MODELS / "hospital" / f"competing_{HORIZON}m.joblib"
    out.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump({"models": {"logistic": model}, "classes": classes, "features": feats, "horizon": HORIZON,
                 "metrics": results, "base_risk": base_risk, "sources": sources}, out)
    reports = REPORTS / "hospital"
    reports.mkdir(parents=True, exist_ok=True)
    report = {"label": args.label, "horizon_months": HORIZON, "patients_by_source": sources, "n_rows": len(used),
              "class_counts": {OUTCOMES[int(c)]: int(n) for c, n in used["target"].value_counts().items()},
              "features": feats, "base_risk": base_risk, "validation_on_hospital": results}
    (reports / "metrics.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    run["results"] = [{"analysis": "hospital", "event": e, "horizon": HORIZON, "model": m, "n": len(hosp),
                       "n_patients": hosp[ID].nunique(), "auc": (r["auc"] or [None])[0],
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
