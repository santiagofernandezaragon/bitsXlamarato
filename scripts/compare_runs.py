"""Compara les execucions de run_pipelines.py i run_dynamic.py (reports/<font>/history.jsonl).

Ús:
    python scripts/compare_runs.py                      # PRO-ACT real
    python scripts/compare_runs.py --synthetic          # dades sintètiques
    python scripts/compare_runs.py --last 5 --metric brier

Una fila per execució i una columna per mètrica, amb la diferència respecte a l'execució
anterior que té aquella mètrica. Per defecte: AUC, índex C i AUC VNI-abans-que-PEG.
"""
import argparse
import shutil

from ela import history
from ela.config import REPORTS


def positive(s: str) -> int:
    n = int(s)
    if n < 1:
        raise argparse.ArgumentTypeError("ha de ser 1 o més")
    return n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true", help="historial de les dades sintètiques")
    ap.add_argument("--last", type=positive, metavar="N", help="només les N últimes execucions")
    ap.add_argument("--metric", nargs="+", choices=list(history.METRICS), help="mètriques a mostrar")
    args = ap.parse_args()

    path = REPORTS / ("synthetic" if args.synthetic else "proact") / history.FILENAME
    if not path.exists():
        raise SystemExit(f"Encara no hi ha historial a {path}. Executa run_pipelines.py o run_dynamic.py.")
    columns, rows = history.comparison(history.load(path), args.metric, args.last)
    if len(columns) == 2:
        raise SystemExit("Cap d'aquestes execucions té la mètrica demanada.")
    print(history.render(columns, rows, shutil.get_terminal_size((120, 24)).columns))
    print("\n✓ millora  ✗ empitjora  = igual  · no calculada  + (al commit) canvis sense desar"
          "\n* ha canviat la n o la prevalença: la diferència no és només del model")


if __name__ == "__main__":
    main()
