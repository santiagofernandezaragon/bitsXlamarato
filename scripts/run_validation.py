"""Pas 3: validació interna-externa (inici bulbar vs espinal) i anàlisis de sensibilitat.

Ús:
    python scripts/run_validation.py --synthetic
    python scripts/run_validation.py                      # dades netejades a data/proact_processed/
    python scripts/run_validation.py --events peg --horizons 6

Sortides a reports/<font>/:
    validation_internal_external.csv
    validation_sensitivity.csv
"""
import argparse
from pathlib import Path

import pandas as pd

from ela import validation
from ela.config import PROACT_PROCESSED_DIR, RAW, REPORTS
from ela.features import prepare_visits
from ela.proact import build_visits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=PROACT_PROCESSED_DIR)
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--n-synthetic", type=int, default=1500)
    ap.add_argument("--events", nargs="+", default=["peg", "niv"])
    ap.add_argument("--horizons", nargs="+", type=float, default=[6])
    ap.add_argument("--n-boot", type=int, default=200)
    args = ap.parse_args()

    source, data_dir = "proact", args.data_dir
    if args.synthetic:
        from ela.synthetic import write
        source, data_dir = "synthetic", write(RAW / "proact_synthetic", n=args.n_synthetic)
        print("⚠ Dades SINTÈTIQUES: els resultats només serveixen per provar el codi.")

    v = prepare_visits(build_visits(data_dir))
    out = REPORTS / source
    out.mkdir(parents=True, exist_ok=True)
    pd.set_option("display.width", 200)

    ie = pd.concat([validation.internal_external(v, e, h, n_boot=args.n_boot)
                    for e in args.events for h in args.horizons], ignore_index=True)
    ie.to_csv(out / "validation_internal_external.csv", index=False)
    print("=== Interna-externa (entrenar amb un lloc d'inici, provar amb l'altre) ===")
    print(ie[["fita", "horitzó", "prova amb", "model", "n_pacients_prova", "prevalença_prova",
              "auc", "auc_ic", "cal_slope", "cal_intercept"]].to_string(index=False))

    se = pd.concat([validation.sensitivity(v, e, h, n_boot=args.n_boot)
                    for e in args.events for h in args.horizons], ignore_index=True)
    se.to_csv(out / "validation_sensitivity.csv", index=False)
    print("\n=== Sensibilitat (etiquetes i GRACE_MONTHS) ===")
    print(se.to_string(index=False))
    print(f"\n-> {out}")


if __name__ == "__main__":
    main()
