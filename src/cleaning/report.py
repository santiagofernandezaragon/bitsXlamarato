"""Genera el README.md de data/processed/ amb data dictionary, cobertura i descartats."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

DATA_DICTIONARY = {
    "subjects.csv": [
        ("subject_id", "int, clau primària del subjecte"),
        ("age", "edat en anys (18-100; fora -> NA)"),
        ("sex", "M/F normalitzat"),
        ("ethnicity", "ètnia (raw)"),
        ("race", "raça (flag race_* -> categoria)"),
        ("site_of_onset", "Bulbar/Limb/Limb+Bulbar/Spinal/Other (també via flags i, si no hi ha cap dada explícita, via Location; buit si no consta o es contradiu)"),
        ("site_of_onset_source", "explicit (columna o flags) / location (deduït de Location); NA si no hi ha lloc d'inici"),
        ("site_of_onset_filled", "site_of_onset amb 'Unknown' als que falten"),
        ("onset_delta", "dies des del dia 0 fins a l'inici de símptomes (negatiu)"),
        ("diagnosis_delta", "dies fins al diagnòstic; fora de [-3650,730] -> NA"),
        ("delay_diagnosis_days", "diagnosis_delta - onset_delta"),
        ("el_escorial", "criteris El Escorial"),
        ("used_riluzole", "bool"),
        ("study_arm", "braç de l'assaig (només info, NO feature)"),
        ("died / death_days", "mort i dia de mort"),
        ("gast_time", "dies fins a gastrostomia (mínim AE + Q5b amb Q5a buit); NA si no hi ha esdeveniment"),
        ("gast_event", "1 si gast_time definit; calculat per a tots els pacients, també els que no surten a DEATHDATA"),
        ("gast_prevalent", "1 si l'esdeveniment és prevalent (<=0 o <= diagnosis_delta)"),
        ("gast_source", "alsfrs_q5b / adverse_event / both"),
        ("censor_time / censor_reason", "min(mort, última visita, 730); death/last_visit/admin_730/no_followup (sense visites ni mort)"),
        ("time_days / time_months", "temps d'anàlisi = min(gast_time, censor_time)"),
    ],
    "visits_long.csv": [
        ("subject_id, delta_days, delta_months", "clau visita; delta_months = delta_days/30.44"),
        ("time_since_onset / time_since_diagnosis", "delta - onset/diagnosis_delta"),
        ("q1..q10, r_1..r_3, alsfrs_r_total", "ALSFRS-R per ítem (0-4) i total (0-48); q5b exclos per anti-leakage (q5a buit = 5b respost o ítem perdut). Només al dia exacte del qüestionari"),
        ("bulbar_subscore", "q1+q2+q3"),
        ("fine_motor_subscore", "q4+q5a+q6"),
        ("gross_motor_subscore", "q7+q8+q9"),
        ("respiratory_subscore", "r_1+r_2+r_3"),
        ("fvc_pct / svc_pct", "màxim pct_of_Normal dels 3 intents (0 o >120 -> NA; si falta el pct es calcula amb liters/subject_normal). fvc_pct fa servir SVC quan FVC no està disponible"),
        ("weight_kg / height_cm / bmi", "pes 30-250 kg; alçada 100-250 cm (0->NA, <100->polzades); bmi = pes a la visita / última alçada coneguda^2"),
        ("fvc_pct_days / weight_kg_days", "dia real de la mesura feta servir (sempre <= delta_days)"),
        ("pulse, respiratory_rate, bp_*", "signes vitals"),
        ("<analit>", "labs wide; només analits amb cobertura >=30%"),
    ],
    "features_subject.csv": [
        ("<mesura>_baseline", "valor no nul més proper al dia 0"),
        ("<mesura>_last", "últim valor no nul"),
        ("<mesura>_slope_per_month", "pendent lineal (regressió sobre delta_months)"),
        ("<mesura>_min / _max", "mínim i màxim observats"),
        ("n_visits, first_visit_days, last_visit_days", "cobertura temporal del subjecte"),
    ],
    "labs_long.csv": [
        ("subject_id, delta_days, delta_months, analyte, value, unit_std, test_name_raw",
         "laboratori llarg normalitzat; només analits amb cobertura >=30%"),
    ],
    "events.csv": [
        ("subject_id, delta_days, preferred_term, ...", "AE rellevants de gastrostomia (finestra [-30,3000] dies)"),
    ],
    "neurofilament_long.csv": [("subject_id, delta_days, nfl, nfl_log", "NfL sèric (només SERUM), amb log")],
    "muscle_long.csv": [("subject_id, delta_days, test_name, test_result...", "força muscular + handgrip (opcional)")],
}

DISCARDED = [
    ("CONMEDS", "parsejat però no exportat com a sèrie clínica (no és rellevant per a l'outcome)"),
    ("LABS (analits no mapejats)", "orina, cristalls, morfologia, comentaris, ULN ratios... fora del mapa canònic"),
    ("LABS (analits amb cobertura < 30%)", "es descarten del wide de visits_long (queden registrats aquí)"),
    ("Q5b / AE gastrostomia", "només per a l'outcome; mai entren a features (anti-leakage)"),
    ("files amb delta fora de [-730, 3100]", "massa allunyades del dia 0"),
]


def write_readme(out_dir: Path, data: dict, stats: dict) -> None:
    subjects, visits = data["subjects"], data["visits"]
    als = data["tables"]["ALSFRS"]
    both_boxes = als.loc[als["q5a"].notna() & als["q5b"].notna(), "subject_id"].nunique()
    lines = [
        "# Dades PRO-ACT netejades — bitsXlaMarató 2026",
        "",
        "Pipeline modular (`src/cleaning/`, registre de 17 parsers). Temps zero = dia 0 (randomització).",
        f"Subjectes: **{stats['n_subjects']}** · visites: **{len(visits)}** · "
        f"events gastrostomia: **{stats['events']}** (prevalents: **{stats['prevalent']}**)",
        "",
        "## Fitxers",
        "",
    ]
    for fname, rows in DATA_DICTIONARY.items():
        lines.append(f"### `{fname}`")
        for col, desc in rows:
            lines.append(f"- `{col}` — {desc}")
        lines.append("")
    lines += ["**Unió entre fonts:** FVC, SVC, constants i laboratori són l'última mesura anterior o del mateix "
              "dia, com a molt 92 dies abans (l'alçada, sense límit). Mai una mesura posterior a la visita.", ""]
    lines += ["## Cobertura de features clau (>50% exigida)", ""]
    for c, v in stats["coverage"].items():
        lines.append(f"- `{c}`: {v:.1%}")
    lines += ["", f"Origen del lloc d'inici (pacients amb ALSFRS): {stats['site_source']}"]
    lines += ["", "## Fitxers / registres descartats i motiu", ""]
    for f, why in DISCARDED:
        lines.append(f"- **{f}**: {why}")
    lines += [
        "",
        "## Distribució de l'outcome",
        "",
        f"- gast_event = 1: {stats['events']} ({stats['events']/stats['n_subjects']:.1%})",
        f"- gast_prevalent = 1: {stats['prevalent']}",
        f"- pacients amb Q5a i Q5b omplerts alhora (aquest Q5b no compta com a gastrostomia): {both_boxes}",
        f"- censor_reason: {subjects['censor_reason'].value_counts().to_dict()}",
        f"- gast_source: {subjects.loc[subjects.gast_event==1, 'gast_source'].value_counts().to_dict()}",
        "",
        "## Analits conservats al wide (cobertura >= 30%)",
        "",
        "`" + "`, `".join(sorted(data["kept_analytes"])) + "`",
        "",
    ]
    (out_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")
