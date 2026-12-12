"""Executa els pipelines clínics sobre PRO-ACT (o dades sintètiques).

Ús:
    python scripts/run_pipelines.py                       # dades reals a data/raw/proact/
    python scripts/run_pipelines.py --synthetic           # genera i fa servir dades sintètiques
    python scripts/run_pipelines.py --processed DIR       # dades ja netejades (subjects.csv, visits_long.csv)
    python scripts/run_pipelines.py --events peg niv --horizons 6 12 --no-survival

Sortides (<font> = proact, proact_clean amb --processed, o synthetic):
    reports/<font>/<event>_<H>m/      metrics.json, roc_calibration.png, shap_summary.png, ...
    reports/<font>/survival_<event>/  kaplan_meier.png, cox_hazard_ratios.{csv,png}, metrics.json
    models/<font>/risk_<event>_<H>m.joblib
    data/processed/<font>_visits.parquet
    reports/<font>/history.jsonl      una línia per execució (--label "text"); es compara amb compare_runs.py
"""
import argparse
from pathlib import Path

from ela import history, risk, survival
from ela.config import MODELS, PROACT_DIR, PROCESSED, RAW, REPORTS
from ela.features import landmark_table, prepare_visits
from ela.proact import build_visits
from ela.processed import build_visits_processed


def main() -> None:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--data-dir", type=Path, default=PROACT_DIR, help="CSV originals de PRO-ACT")
    src.add_argument("--processed", type=Path, metavar="DIR",
                     help="dades netejades (subjects.csv i visits_long.csv), en lloc de --data-dir")
    src.add_argument("--synthetic", action="store_true", help="usa dades sintètiques (no reals!)")
    ap.add_argument("--n-synthetic", type=int, default=1500)
    ap.add_argument("--events", nargs="+", default=["peg", "niv", "death"])
    ap.add_argument("--horizons", nargs="+", type=float, default=[6, 12])
    ap.add_argument("--no-survival", action="store_true")
    ap.add_argument("--impute-all", action=argparse.BooleanOptionalAction, default=None,
                    help="l'XGBoost també rep les dades imputades amb la mediana de cada fold, sense NaN "
                         "(per defecte, només amb --processed)")
    ap.add_argument("--label", help="etiqueta de l'execució a l'historial (vegeu compare_runs.py)")
    args = ap.parse_args()
    impute_all = bool(args.processed) if args.impute_all is None else args.impute_all
    run = history.new_run("run_pipelines", args.label)
    run["impute_all"] = impute_all
    print(f"XGBoost {'amb imputació (mediana de cada fold)' if impute_all else 'amb els NaN tal com són'}")

    source = "proact_clean" if args.processed else "proact"
    data_dir = args.data_dir
    if args.synthetic:
        from ela.synthetic import write
        source = "synthetic"
        data_dir = write(RAW / "proact_synthetic", n=args.n_synthetic)
        print(f"⚠ Dades SINTÈTIQUES a {data_dir}: els resultats no tenen cap valor clínic.")

    visits = prepare_visits(build_visits_processed(args.processed) if args.processed
                            else build_visits(data_dir))
    print(f"{len(visits)} visites, {visits['subject_id'].nunique()} pacients")
    PROCESSED.mkdir(parents=True, exist_ok=True)
    visits.to_parquet(PROCESSED / f"{source}_visits.parquet", index=False)

    reports, models = REPORTS / source, MODELS / source

    print("\n=== Risc (fita dins de H mesos des de la primera visita) ===")
    for event in args.events:
        for h in args.horizons:
            try:
                res = risk.run(visits, event, h, impute_all=impute_all)
            except ValueError as e:
                print(f"  {event} {h:g}m: {e}")
                continue
            run["results"] += history.risk_rows(res)
            out = risk.save_report(res, landmark_table(visits, res.features), reports, models)
            ms = "  ".join(f"{k}: AUC {m['auc']:.3f} [{m['auc_lo']:.3f}-{m['auc_hi']:.3f}] Brier {m['brier']:.3f}"
                           for k, m in res.metrics.items())
            print(f"  {event:5s} {h:>4g}m  n={res.n:5d}  prev={res.prevalence:.2f}  {ms}")
            print(f"        -> {out}")

    if not args.no_survival:
        print("\n=== Supervivència / temps fins a fita (Cox) ===")
        for event in args.events:
            try:
                res = survival.run(visits, event)
            except ValueError as e:
                print(f"  {event}: {e}")
                continue
            run["results"] += history.survival_rows(res)
            out = survival.save_report(res, reports)
            print(f"  {event:5s} n={res.n:5d}  events={res.n_events:5d}  C-index CV={res.c_index_cv:.3f}  -> {out}")
            print(res.summary.round(3).to_string())

    print(f"\nHistorial -> {history.append(run, reports)}")


if __name__ == "__main__":
    main()
