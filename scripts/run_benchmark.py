"""Comparació de models (naïf, Lizio, dinàmic logístic, dinàmic XGBoost) per fita i horitzó.

Ús:
    python scripts/run_benchmark.py --synthetic
    python scripts/run_benchmark.py                       # dades netejades a data/proact_processed/
    python scripts/run_benchmark.py --events peg --horizons 6

Sortides a reports/<font>/:
    benchmark.csv                    taula amb AUC, Brier, Brier escalat, pendent i intercept de
                                     calibratge, amb IC 95 % per bootstrap de pacients
    benchmark_<fita>_<H>m/           calibratge + corba de decisió, metrics.json
                                     (+ missingness.csv amb --missingness)
"""
import argparse
from pathlib import Path

from ela import benchmark
from ela.config import PROACT_PROCESSED_DIR, RAW, REPORTS
from ela.features import prepare_visits
from ela.proact import build_visits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=PROACT_PROCESSED_DIR)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n-synthetic", type=int, default=1500)
    ap.add_argument("--events", nargs="+", default=["peg", "niv"])
    ap.add_argument("--horizons", nargs="+", type=float, default=[3, 6, 12])
    ap.add_argument("--n-boot", type=int, default=500)
    ap.add_argument("--missingness", action="store_true",
                    help="afegeix les variants per detectar si XGBoost aprofita les dades absents")
    args = ap.parse_args()

    source, data_dir = "proact", args.data_dir
    if args.synthetic:
        from ela.synthetic import write
        source, data_dir = "synthetic", write(RAW / "proact_synthetic", n=args.n_synthetic)
        print("⚠ Dades SINTÈTIQUES: els resultats només serveixen per provar el codi.")

    v = prepare_visits(build_visits(data_dir))
    reports = REPORTS / source
    bms = []
    for event in args.events:
        for h in args.horizons:
            try:
                bm = benchmark.run(v, event, h, n_boot=args.n_boot, missingness=args.missingness)
            except ValueError as e:
                print(f"  {e}")
                continue
            bms.append(bm)
            out = benchmark.save_report(bm, reports)
            print(f"{event} {h:g}m  pacients={bm.n_patients}  prevalença={bm.prevalence:.2f}  -> {out}")
            for name, r in bm.results.items():
                a, s, c = r["auc"], r["cal_slope"], r["scaled_brier"]
                print(f"   {name:25s} AUC {a[0]:.3f} [{a[1]:.3f}-{a[2]:.3f}]  "
                      f"pendent cal. {s[0]:.2f}  Brier escalat {c[0]:.3f}")
            for msg in bm.warnings:
                print(f"   ⚠ {msg}")
    if bms:
        reports.mkdir(parents=True, exist_ok=True)
        benchmark.table(bms).to_csv(reports / "benchmark.csv", index=False)
        print(f"\nTaula: {reports / 'benchmark.csv'}")


if __name__ == "__main__":
    main()
