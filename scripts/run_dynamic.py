"""Prioritats 1 i 2 del repte: predicció dinàmica (a cada visita) i riscos competitius.

Ús:
    python scripts/run_dynamic.py --synthetic          # proves sense dades reals
    python scripts/run_dynamic.py                      # dades netejades a data/proact_processed/
    python scripts/run_dynamic.py --processed DIR      # dades netejades d'una altra carpeta -> font proact_clean
    python scripts/run_dynamic.py --horizons 6 12 --competing-horizons 6 12

Sortides a reports/<font>/ (<font> = proact, proact_clean amb --processed, o synthetic):
    dynamic_<fita>_<H>m/   AUC per nº de visita, calibratge, trajectòries de risc de pacients
    competing_<H>m/        CIF Aalen-Johansen (total, bulbar, espinal) i probabilitats per pacient
Models a models/<font>/ (dynamic_*.joblib, competing_*.joblib) per a l'app.
Historial: una línia per execució a reports/<font>/history.jsonl (--label "text"); vegeu compare_runs.py.
"""
import argparse
from pathlib import Path

from ela import competing, dynamic, history
from ela.config import MODELS, PROACT_PROCESSED_DIR, RAW, REPORTS
from ela.features import prepare_visits
from ela.proact import build_visits


def main() -> None:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group()
    src.add_argument("--data-dir", type=Path, default=PROACT_PROCESSED_DIR,
                     help="CSV originals de PRO-ACT o dades netejades (es detecta sol)")
    src.add_argument("--processed", type=Path, metavar="DIR",
                     help="dades netejades; com --data-dir, però els resultats van a la font proact_clean")
    src.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n-synthetic", type=int, default=1500)
    ap.add_argument("--events", nargs="+", default=["peg", "niv"])
    ap.add_argument("--horizons", nargs="+", type=float, default=[6, 12])
    ap.add_argument("--competing-horizons", "--competing-horizon", dest="competing_horizons",
                    nargs="+", type=float, default=[6, 12])
    ap.add_argument("--impute-all", action=argparse.BooleanOptionalAction, default=True,
                    help="l'XGBoost també rep les dades imputades amb la mediana de cada fold, sense NaN "
                         "(per defecte sí; --no-impute-all per comparar)")
    ap.add_argument("--label", help="etiqueta de l'execució a l'historial (vegeu compare_runs.py)")
    args = ap.parse_args()
    impute_all = args.impute_all
    run = history.new_run("run_dynamic", args.label)
    run["impute_all"] = impute_all
    print(f"XGBoost {'amb imputació (mediana de cada fold)' if impute_all else 'amb els NaN tal com són'}")

    source, data_dir = "proact_clean" if args.processed else "proact", args.data_dir
    if args.synthetic:
        from ela.synthetic import write
        source, data_dir = "synthetic", write(RAW / "proact_synthetic", n=args.n_synthetic)
        print("⚠ Dades SINTÈTIQUES: els resultats només serveixen per provar el codi.")

    v = prepare_visits(build_visits(args.processed or data_dir))
    reports, models = REPORTS / source, MODELS / source
    many = v.groupby("subject_id").size().loc[lambda s: s >= 5].index
    examples = v[v["subject_id"].isin(many[:40])]   # els informes trien els que tenen visites prèvies
    print(f"{len(v)} visites, {v['subject_id'].nunique()} pacients\n")

    print("=== 1 · Predicció dinàmica (un landmark per visita) ===")
    for event in args.events:
        for h in args.horizons:
            try:
                res = dynamic.run(v, event, h, impute_all=impute_all)
            except ValueError as e:
                print(f"  {event} {h:g}m: {e}")
                continue
            run["results"] += history.dynamic_rows(res)
            out = dynamic.save_report(res, reports, models, examples)
            ms = "  ".join(f"{k}: AUC {m['auc']:.3f} [{m['auc_lo']:.3f}-{m['auc_hi']:.3f}]"
                           for k, m in res.metrics.items())
            print(f"  {event:4s} {h:>3g}m  landmarks={res.n_rows:6d}  pacients={res.n_patients:5d}  "
                  f"prev={res.prevalence:.2f}  {ms}")
            print("      " + res.metrics_by_visit.round(3).to_string(index=False).replace("\n", "\n      "))
            print(f"      -> {out}")

    print("\n=== 2 · Riscos competitius: què arriba primer? ===")
    fe = competing.first_event_frame(v)
    _, table = competing.cumulative_incidence(fe)
    print(table.round(3).to_string(index=False))
    for h in args.competing_horizons:
        print(f"  --- model multiclasse a {h:g} mesos")
        try:
            cres = competing.run_dynamic(v, h, impute_all=impute_all)
            run["results"] += history.competing_rows(cres)
            for k, m in cres.metrics.items():
                extra = f"  AUC VNI-abans-que-PEG={m['auc_niv_before_peg']:.3f}" if "auc_niv_before_peg" in m else ""
                per = ", ".join(f"{c}: {a:.3f}" for c, a in m["auc_per_class"].items())
                print(f"  {k}: AUC macro={m['auc_macro_ovr']:.3f} ({per}){extra}")
            print(f"  classes: {cres.class_counts}  risc mitjà: "
                  + ", ".join(f"{c}={x:.3f}" for c, x in cres.base_risk.items()))
        except ValueError as e:
            print(f"  model multiclasse: {e}")
            cres = None
        print(f"  -> {competing.save_report(fe, cres, reports, models, examples)}")
    print(f"\nHistorial -> {history.append(run, reports)}")


if __name__ == "__main__":
    main()
