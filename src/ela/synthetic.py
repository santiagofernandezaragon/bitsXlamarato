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
    rng2 = np.random.default_rng(seed + 1)   # FVC i pes: generador a part per no alterar la resta
    alsfrs_rows, hist_rows, death_rows, demo_rows = [], [], [], []
    fvc_rows, vital_rows = [], []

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
        # FVC (% del teòric) cau quan comença l'afectació respiratòria; pes, quan comença la bulbar
        male = sex == "Male"
        fvc0 = float(np.clip(rng2.normal(92, 12), 60, 130))
        normal_l = float(rng2.normal(4.3 if male else 3.3, 0.35))
        w0 = float(rng2.normal(80 if male else 65, 11))
        height = float(rng2.normal(176 if male else 163, 7))
        in_pounds = rng2.random() < 0.2
        fvc_pct_only_liters = rng2.random() < 0.1

        def fvc_at(m: float) -> float:
            loss = max(0.0, m - start["resp"] + 4) * region_rate["resp"] * 9
            return float(np.clip(fvc0 - loss + rng2.normal(0, 4), 8, 140))

        def weight_at(m: float) -> float:
            months_bulbar = max(0.0, m - start["bulbar"])
            frac = 0.002 * m + 0.012 * months_bulbar * region_rate["bulbar"]
            return float(w0 * max(0.6, 1 - frac) + rng2.normal(0, 0.8))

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

            if rng2.random() < 0.85:  # FVC: no sempre es mesura
                trials = [fvc_at(m) for _ in range(int(rng2.integers(1, 4)))]
                frow = {"subject_id": sid, "Forced_Vital_Capacity_Delta": round(vd) - int(rng2.integers(0, 3)),
                        "subject_normal": round(normal_l, 2), "Forced_Vital_Capacity_Units": "Liters"}
                for i, pct in enumerate(trials, start=1):
                    frow[f"Subject_Liters_Trial_{i}"] = round(pct / 100 * normal_l, 2)
                    frow[f"pct_of_Normal_Trial_{i}"] = np.nan if fvc_pct_only_liters else round(pct, 1)
                fvc_rows.append(frow)
            if rng2.random() < 0.8:  # pes
                w = weight_at(m)
                vital_rows.append({"subject_id": sid, "Vital_Signs_Delta": round(vd),
                                   "Weight": round(w / 0.45359237 if in_pounds else w, 1),
                                   "Weight_Units": "Pounds" if in_pounds else "Kilograms",
                                   "Height": round(height, 1) if vd == 0 else np.nan,
                                   "Height_Units": "Centimeters" if vd == 0 else np.nan,
                                   "Baseline_Weight": np.nan, "Endpoint_Weight": np.nan})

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
        "FVC": pd.DataFrame(fvc_rows),
        "VitalSigns": pd.DataFrame(vital_rows),
    }


def write(out_dir: str | Path, n: int = 1500, seed: int = RANDOM_STATE) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, df in generate(n, seed).items():
        df.to_csv(out / f"PROACT_{name.upper()}.csv", index=False)
    return out


def cleaning_tables(n: int = 300, seed: int = RANDOM_STATE) -> dict[str, pd.DataFrame]:
    """Les mateixes dades sintètiques tal com surten dels parsers de `src/cleaning`."""
    rng = np.random.default_rng(seed + 2)
    raw = generate(n, seed)
    als = raw["ALSFRS"].rename(columns={
        "ALSFRS_Delta": "delta_days", "Q1_Speech": "q1", "Q2_Salivation": "q2", "Q3_Swallowing": "q3",
        "Q4_Handwriting": "q4", "Q5a_Cutting_without_Gastrostomy": "q5a", "Q5b_Cutting_with_Gastrostomy": "q5b",
        "Q6_Dressing_and_Hygiene": "q6", "Q7_Turning_in_Bed": "q7", "Q8_Walking": "q8",
        "Q9_Climbing_Stairs": "q9", "Q10_Respiratory": "q10",
        "R_1_Dyspnea": "r_1", "R_2_Orthopnea": "r_2", "R_3_Respiratory_Insufficiency": "r_3"})
    als["alsfrs_r_total"] = np.nan
    # Un "assaig" omple sempre les caselles 5a i 5b (passa a PRO-ACT): allà el 5b no és gastrostomia
    both_boxes = als["subject_id"] % 12 == 0
    als["q5a"] = als["q5a"].where(~both_boxes, als["q5a"].fillna(als["q5b"]))
    als["q5b"] = als["q5b"].where(~both_boxes, als["q5a"])
    fvc = raw["FVC"].rename(columns={"Forced_Vital_Capacity_Delta": "delta_days"})
    fvc["fvc_pct"] = fvc[[f"Subject_Liters_Trial_{i}" for i in (1, 2, 3)]].max(axis=1) / fvc["subject_normal"] * 100
    vit = raw["VitalSigns"].rename(columns={"Vital_Signs_Delta": "delta_days", "Height": "height_cm"})
    vit["weight_kg"] = vit["Weight"].where(vit["Weight_Units"] != "Pounds", vit["Weight"] * 0.45359237)
    extra = vit.sample(frac=0.2, random_state=seed)             # dies només amb constants
    extra["delta_days"] += 40
    vit = pd.concat([vit, extra], ignore_index=True)
    for c in ("pulse", "respiratory_rate", "bp_systolic", "bp_diastolic"):
        vit[c] = 80.0
    labs = als[["subject_id", "delta_days"]].assign(analyte="albumin", value=rng.normal(43, 3, len(als)))

    demo = raw["demographics"].rename(columns={"Age": "age", "Sex": "sex"}).assign(ethnicity=None, race=None)
    demo["sex"] = demo["sex"].str[0]
    hist = raw["AlsHistory"].rename(columns={"Onset_Delta": "onset_delta", "Diagnosis_Delta": "diagnosis_delta",
                                             "Site_of_Onset": "site_of_onset"})
    hist["site_of_onset"] = hist["site_of_onset"].str.replace("Onset: ", "")
    hist["site_of_onset_source"] = pd.Series("explicit", index=hist.index).where(hist["site_of_onset"].notna())
    hist["diagnosis_delta"] = hist["diagnosis_delta"].where(hist["subject_id"] % 12 != 0)   # i no hi informa
    hist["delay_diagnosis_days"] = hist["diagnosis_delta"] - hist["onset_delta"]
    hist["disease_duration"] = np.nan
    death = raw["DeathData"].rename(columns={"Subject_Died": "died", "Death_Days": "death_days"})
    death["died"] = death["died"].eq("Yes")
    ids = demo.loc[rng.random(len(demo)) < 0.05, "subject_id"]  # gastrostomies per esdeveniment advers
    adverse = pd.DataFrame({"subject_id": ids, "delta_days": rng.integers(30, 400, len(ids)),
                            "preferred_term": "Gastrostomy", "lowest_level_term": "", "severity": "",
                            "outcome": "", "is_gastrostomy": True})
    per_subject = {"ELESCORIAL": ["el_escorial"], "RILUZOLE": ["used_riluzole"], "TREATMENT": ["study_arm"],
                   "FAMILYHISTORY": ["family_hx_als_mutation", "family_hx_neuro_disease"]}
    return {"ALSFRS": als, "FVC": fvc, "SVC": fvc[["subject_id", "delta_days"]].head(0).assign(svc_pct=0.0),
            "VITALSIGNS": vit, "LABS": labs, "DEMOGRAPHICS": demo, "ALSHISTORY": hist, "DEATHDATA": death,
            "ADVERSEEVENTS": adverse,
            **{t: demo[["subject_id"]].assign(**dict.fromkeys(cols)) for t, cols in per_subject.items()}}


def write_processed(out_dir: str | Path, n: int = 300, seed: int = RANDOM_STATE) -> Path:
    """subjects.csv i visits_long.csv sintètics, muntats amb el codi real de `src/cleaning`."""
    from cleaning.build import build_subjects, build_visits_long
    from cleaning.outcome import all_subject_ids, build_outcome, gastrostomy_events

    t = cleaning_tables(n, seed)
    outcome = build_outcome(t["ALSFRS"], gastrostomy_events(t["ADVERSEEVENTS"]), t["ALSHISTORY"], t["DEATHDATA"],
                            [t["ALSFRS"], t["FVC"], t["SVC"], t["VITALSIGNS"]], all_subject_ids(t))
    subjects = build_subjects(t, outcome)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    subjects.to_csv(out / "subjects.csv", index=False)
    build_visits_long(t, subjects)[0].to_csv(out / "visits_long.csv", index=False)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out_dir")
    ap.add_argument("--n", type=int, default=1500)
    ap.add_argument("--seed", type=int, default=RANDOM_STATE)
    a = ap.parse_args()
    print(f"Escrit a {write(a.out_dir, a.n, a.seed)}")
