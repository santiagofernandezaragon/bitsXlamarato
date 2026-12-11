"""Generador de dades SINTÈTIQUES amb el format de PRO-ACT.

Serveix per provar els pipelines i l'app abans de tenir les dades reals.
Les dinàmiques són plausibles (inici bulbar/espinal, progressió heterogènia,
PEG quan cau la deglució, VNI i mort quan cau la respiració), però
NO tenen cap valor clínic: no reporteu mai resultats sobre aquestes dades.

Ús:
    python -m ela.synthetic data/raw/proact_synthetic --n 1500
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from .config import RANDOM_STATE

DAYS_PER_MONTH = 30.44

# Ítems per regió, en l'ordre del CSV de PRO-ACT
REGION_ITEMS = {
    "bulbar": ["Q1_Speech", "Q2_Salivation", "Q3_Swallowing"],
    "arm": ["Q4_Handwriting", "Q5_Cutting", "Q6_Dressing_and_Hygiene"],
    "leg": ["Q7_Turning_in_Bed", "Q8_Walking", "Q9_Climbing_Stairs"],
    "resp": ["R_1_Dyspnea", "R_2_Orthopnea", "R_3_Respiratory_Insufficiency"],
}


def generate(n: int = 1500, seed: int = RANDOM_STATE, old_alsfrs_frac: float = 0.05) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    alsfrs_rows, hist_rows, death_rows, demo_rows = [], [], [], []

    for sid in range(1, n + 1):
        age = float(np.clip(rng.normal(56, 11), 25, 85))
        sex = rng.choice(["Male", "Female"], p=[0.62, 0.38])
        bulbar = rng.random() < 0.25 + 0.004 * (age - 56)
        onset_days = -rng.uniform(150, 900)              # inici de símptomes abans de l'assaig
        diagnosis_days = onset_days + rng.uniform(60, min(400, -onset_days))
        # Velocitat global (punts ALSFRS-R / mes): més ràpida si és bulbar o gran
        rate = rng.lognormal(np.log(0.8), 0.5) * (1.3 if bulbar else 1.0) * (1 + 0.01 * (age - 56))

        onset_region = "bulbar" if bulbar else rng.choice(["arm", "leg"])
        start = {r: rng.uniform(4, 20) for r in REGION_ITEMS}  # mesos des de l'inici
        start[onset_region] = 0.0
        start["resp"] = max(start["resp"], rng.uniform(8, 24))
        region_rate = {r: rate / 3 * rng.uniform(0.6, 1.4) for r in REGION_ITEMS}

        def scores_at(m: float) -> dict[str, int]:
            out = {}
            for region, items in REGION_ITEMS.items():
                loss = max(0.0, m - start[region]) * region_rate[region]
                for k, item in enumerate(items):
                    s = 4 - loss * rng.uniform(0.8, 1.2) - 0.3 * k * (loss > 0) + rng.normal(0, 0.25)
                    out[item] = int(np.clip(np.round(s), 0, 4))
            return out

        # Mort: quan la respiració està molt afectada (+ soroll)
        resp_floor_month = start["resp"] + 9 / region_rate["resp"]
        death_month = resp_floor_month + rng.normal(0, 3)
        max_follow_month = (-onset_days) / DAYS_PER_MONTH + 24
        died = death_month < max_follow_month
        death_days = onset_days + death_month * DAYS_PER_MONTH

        # Visites: cada ~1-3 mesos durant l'assaig (fins a 18 mesos), amb abandonaments
        n_visits = int(rng.integers(2, 13))
        visit_days = np.cumsum(np.r_[0, rng.uniform(25, 95, n_visits - 1)])
        old_format = rng.random() < old_alsfrs_frac
        gastro = False
        for vd in visit_days:
            m = (vd - onset_days) / DAYS_PER_MONTH
            if died and vd >= death_days:
                break
            s = scores_at(m)
            if s["Q3_Swallowing"] <= 1 and rng.random() < 0.7:
                gastro = True
            row = {"subject_id": sid, "ALSFRS_Delta": round(vd)}
            row.update({k: v for k, v in s.items() if k != "Q5_Cutting"})
            row["Q5a_Cutting_without_Gastrostomy"] = np.nan if gastro else s["Q5_Cutting"]
            row["Q5b_Cutting_with_Gastrostomy"] = s["Q5_Cutting"] if gastro else np.nan
            if old_format:  # ALSFRS antic: un sol ítem respiratori
                row["Q10_Respiratory"] = int(np.round(np.mean([s[i] for i in REGION_ITEMS["resp"]])))
                for i in REGION_ITEMS["resp"]:
                    row[i] = np.nan
            if rng.random() < 0.02:  # alguns valors perduts
                row["Q2_Salivation"] = np.nan
            alsfrs_rows.append(row)

        hist_rows.append({"subject_id": sid, "Onset_Delta": round(onset_days),
                          "Diagnosis_Delta": round(diagnosis_days),
                          "Site_of_Onset": "Onset: Bulbar" if bulbar else "Onset: Limb"})
        demo_rows.append({"subject_id": sid, "Age": round(age, 1), "Sex": sex})
        if died:
            death_rows.append({"subject_id": sid, "Subject_Died": "Yes", "Death_Days": round(death_days)})
        elif rng.random() < 0.5:
            death_rows.append({"subject_id": sid, "Subject_Died": "No", "Death_Days": np.nan})

    return {
        "ALSFRS": pd.DataFrame(alsfrs_rows),
        "AlsHistory": pd.DataFrame(hist_rows),
        "DeathData": pd.DataFrame(death_rows),
        "demographics": pd.DataFrame(demo_rows),
    }


def write(out_dir: str | Path, n: int = 1500, seed: int = RANDOM_STATE) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in generate(n, seed).items():
        df.to_csv(out / f"PROACT_{name.upper()}.csv", index=False)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=RANDOM_STATE)
    a = ap.parse_args()
    print(f"Escrit a {write(a.out_dir, a.n, a.seed)}")
