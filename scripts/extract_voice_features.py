"""Extreu característiques acústiques de tots els àudios de VOC-ALS.

Ús:
    python scripts/extract_voice_features.py [--opensmile]

Sortida: data/processed/voice_features.parquet (una fila per àudio)
"""
import argparse

import pandas as pd

from ela.config import PROCESSED
from ela.voc_als import index_audio
from ela.voice import features_for_task


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--opensmile", action="store_true", help="afegeix eGeMAPS (88 features)")
    args = ap.parse_args()

    audio = index_audio()
    if audio.empty:
        raise SystemExit("No hi ha àudios a data/raw/voc_als/")
    print(f"{len(audio)} àudios, {audio['subject_id'].nunique()} participants")
    print(audio["task"].value_counts(dropna=False))

    rows = []
    for r in audio.itertuples():
        if r.task is None:
            print(f"  [salta] tasca desconeguda: {r.path}")
            continue
        try:
            rows.append({"subject_id": r.subject_id, "task": r.task,
                         **features_for_task(r.path, r.task, args.opensmile)})
        except Exception as e:  # un àudio dolent no ha d'aturar-ho tot
            print(f"  [error] {r.path}: {e}")

    PROCESSED.mkdir(parents=True, exist_ok=True)
    out = PROCESSED / "voice_features.parquet"
    pd.DataFrame(rows).to_parquet(out, index=False)
    print(f"Desat a {out}")


if __name__ == "__main__":
    main()
