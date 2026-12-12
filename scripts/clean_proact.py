"""Pipeline de neteja PRO-ACT -> data/processed/.

Ús:  python3 scripts/clean_proact.py [--src datasets] [--out data/processed]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from cleaning.parsers import PARSERS, parse_all
from cleaning.build import write_all
from cleaning.validate import validate
from cleaning.report import write_readme


def main():
    ap = argparse.ArgumentParser(description="Neteja modular de PRO-ACT")
    ap.add_argument("--src", default="datasets", help="directori amb els F_PROACT_*.csv")
    ap.add_argument("--out", default="data/processed", help="directori de sortida")
    args = ap.parse_args()

    src, out = Path(args.src), Path(args.out)
    print(f"📥 Parsers registrats: {len(PARSERS)} -> {sorted(PARSERS)}")
    tables = parse_all(src)
    for name, df in tables.items():
        print(f"  ✓ {name}: {len(df):,} files, {df['subject_id'].nunique():,} subjectes")

    print("🔨 Construint sortides...")
    data = write_all(out, tables)

    print("🔍 Validant (falla loudly si alguna cosa no quadrà)...")
    stats = validate(data)
    print(f"  ✓ subjectes={stats['n_subjects']} events={stats['events']} prevalents={stats['prevalent']}")
    print("  ✓ cobertura:", {k: f"{v:.0%}" for k, v in stats["coverage"].items()})

    print("  ✓ lloc d'inici, pacients amb ALSFRS (explicit = ja constava; location = recuperat):", stats["site_source"])

    write_readme(out, data, stats)
    print(f"✅ Sortides a {out}/: subjects.csv, visits_long.csv, features_subject.csv, "
          f"labs_long.csv, events.csv, neurofilament_long.csv, muscle_long.csv, README.md")


if __name__ == "__main__":
    main()
