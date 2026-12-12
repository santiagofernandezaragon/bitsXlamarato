"""Mapa de normalització d'analits de LABS: nom -> analít canònic + conversió d'unitats.

Cada entrada: test_name (tal com arriba, normalitzat a minúscules sense puntuaration extra)
-> (analyte, unit_std, factor) on value_std = value * factor.
Els analits no mapejats (orina, cristalls, morfologia, comentaris...) es descarten.
RANGES: rangs clínics plausibles per filtrar outliers (fora -> NA).
"""
from __future__ import annotations

# factor de conversió a la unitat estàndard
ANALYTE_MAP = {
    "creatinine": ("creatinine", "umol/L", 1.0),
    "creatinine rate blanked 2dp": ("creatinine", "umol/L", 1.0),
    "creatinine enzymatic": ("creatinine", "umol/L", 1.0),
    "uric acid": ("uric_acid", "umol/L", 1.0),
    "urate": ("uric_acid", "umol/L", 1.0),
    "albumin": ("albumin", "g/L", 1.0),
    "albumin bcg": ("albumin", "g/L", 1.0),
    "total cholesterol": ("cholesterol", "mmol/L", 1.0),
    "cholesterol": ("cholesterol", "mmol/L", 1.0),
    "hdl cholesterol": ("hdl_cholesterol", "mmol/L", 1.0),
    "hdl": ("hdl_cholesterol", "mmol/L", 1.0),
    "ldl cholesterol": ("ldl_cholesterol", "mmol/L", 1.0),
    "ldl": ("ldl_cholesterol", "mmol/L", 1.0),
    "triglycerides": ("triglycerides", "mmol/L", 1.0),
    "hemoglobin": ("hemoglobin", "g/L", 1.0),
    "hematocrit": ("hematocrit", "%", 1.0),
    "white blood cell wbc": ("wbc", "10E9/L", 1.0),
    "leukocytes": ("wbc", "10E9/L", 1.0),
    "platelets": ("platelets", "10E9/L", 1.0),
    "red blood cells rbc": ("rbc", "10E12/L", 1.0),
    "glucose": ("glucose", "mmol/L", 1.0),
    "glucose urine": ("glucose", "mmol/L", 1.0),
    "sodium": ("sodium", "mmol/L", 1.0),
    "potassium": ("potassium", "mmol/L", 1.0),
    "chloride": ("chloride", "mmol/L", 1.0),
    "bicarbonate": ("bicarbonate", "mmol/L", 1.0),
    "carbon dioxide": ("co2", "mmol/L", 1.0),
    "calcium": ("calcium", "mmol/L", 1.0),
    "calcium edta": ("calcium", "mmol/L", 1.0),
    "magnesium": ("magnesium", "mmol/L", 1.0),
    "phosphorus": ("phosphorus", "mmol/L", 1.0),
    "phosphate": ("phosphorus", "mmol/L", 1.0),
    "blood urea nitrogen bun": ("bun", "mmol/L", 1.0),
    "urea nitrogen quantitative": ("bun", "mmol/L", 1.0),
    "alt sgpt": ("alt", "U/L", 1.0),
    "alanine aminotransferase": ("alt", "U/L", 1.0),
    "ast sgot": ("ast", "U/L", 1.0),
    "aspartate aminotransferase": ("ast", "U/L", 1.0),
    "alkaline phosphatase": ("alp", "U/L", 1.0),
    "alkaline phosphatase qt": ("alp", "U/L", 1.0),
    "gamma glutamyltransferase": ("ggt", "U/L", 1.0),
    "bilirubin total": ("bilirubin_total", "umol/L", 1.0),
    "bilirubin": ("bilirubin_total", "umol/L", 1.0),
    "total bilirubin": ("bilirubin_total", "umol/L", 1.0),
    "bilirubin direct": ("bilirubin_direct", "umol/L", 1.0),
    "creatine kinase": ("ck", "U/L", 1.0),
    "lactate dehydrogenase": ("ldh", "U/L", 1.0),
    "protein": ("protein_total", "g/L", 1.0),
    "total protein": ("protein_total", "g/L", 1.0),
    "globulin": ("globulin", "g/L", 1.0),
    "c reactive protein": ("crp", "mg/L", 1.0),
    "gfr": ("egfr", "mL/min/1.73m2", 1.0),
    "estimated glomerular filtration rate": ("egfr", "mL/min/1.73m2", 1.0),
    "glomerular filtration rate estimated": ("egfr", "mL/min/1.73m2", 1.0),
    "absolute neutrophil count": ("neutrophils_abs", "10E9/L", 1.0),
    "absolute lymphocyte count": ("lymphocytes_abs", "10E9/L", 1.0),
    "absolute eosinophil count": ("eosinophils_abs", "10E9/L", 1.0),
    "absolute monocyte count": ("monocytes_abs", "10E9/L", 1.0),
    "absolute basophil count": ("basophils_abs", "10E9/L", 1.0),
    "neutrophils": ("neutrophils_pct", "%", 1.0),
    "lymphocytes": ("lymphocytes_pct", "%", 1.0),
    "monocytes": ("monocytes_pct", "%", 1.0),
    "eosinophils": ("eosinophils_pct", "%", 1.0),
    "basophils": ("basophils_pct", "%", 1.0),
    "mean corpuscular volume": ("mcv", "fL", 1.0),
    "mean corpuscular hemoglobin": ("mch", "pg", 1.0),
    "mean corpuscular hemoglobin concentration": ("mchc", "g/L", 1.0),
    "rbc distribution width": ("rdw", "%", 1.0),
    "prothrombin time clotting": ("pt", "s", 1.0),
    "prothrombin time": ("pt", "s", 1.0),
    "partial thromboplastin time": ("ptt", "s", 1.0),
    "international normalized ratio clotting": ("inr", "ratio", 1.0),
    "hba1c glycated hemoglobin": ("hba1c", "%", 1.0),
    "hba1c ngsp": ("hba1c", "%", 1.0),
}

# Conversió d'unitats d'origen -> unitat estàndard: (unit_origen, factor)
UNIT_CONV = {
    "umol/L": ("umol/L", 1.0), "mmol/L": ("umol/L", 1000.0),  # per urat mmol/L -> umol/L
    "mg/dL": ("mg/dL", 1.0),
    "g/L": ("g/L", 1.0), "g/dL": ("g/dL", 1.0),
    "U/L": ("U/L", 1.0), "IU/L": ("U/L", 1.0),
    "10E9/L": ("10E9/L", 1.0), "10E12/L": ("10E12/L", 1.0),
    "%": ("%", 1.0), "fL": ("fL", 1.0), "pg": ("pg", 1.0),
    "s": ("s", 1.0), "ratio": ("ratio", 1.0), "mg/L": ("mg/L", 1.0),
    "mL/min/1.73m^2": ("mL/min/1.73m2", 1.0),
}

# Conversions específiques per analít (quan la unitat estàndard difereix)
# clau: (analyte, unit_origen) -> factor cap a unit_std
ANALYTE_UNIT_FACTOR = {
    ("creatinine", "mg/dL"): 88.4,          # mg/dL -> umol/L
    ("uric_acid", "mg/dL"): 59.48,          # mg/dL -> umol/L
    ("uric_acid", "mmol/L"): 1000.0,
    ("albumin", "g/dL"): 10.0,              # g/dL -> g/L
    ("cholesterol", "mg/dL"): 0.02586,      # mg/dL -> mmol/L
    ("hdl_cholesterol", "mg/dL"): 0.02586,
    ("ldl_cholesterol", "mg/dL"): 0.02586,
    ("triglycerides", "mg/dL"): 0.01129,
    ("hemoglobin", "g/dL"): 10.0,           # g/dL -> g/L
    ("protein_total", "g/dL"): 10.0,
    ("globulin", "g/dL"): 10.0,
    ("mchc", "g/dL"): 10.0,
    ("glucose", "mg/dL"): 0.0555,           # mg/dL -> mmol/L
    ("bun", "mg/dL"): 0.357,
    ("bilirubin_total", "mg/dL"): 17.1,
    ("bilirubin_direct", "mg/dL"): 17.1,
    ("wbc", "10E12/L"): 0.001,              # 10E12/L -> 10E9/L
    ("rbc", "10E9/L"): 1000.0,              # 10E9/L -> 10E12/L
}

# Rangs clínics plausibles (unitat estàndard); fora -> NA
RANGES = {
    "creatinine": (20, 2000), "uric_acid": (60, 1200), "albumin": (15, 70),
    "cholesterol": (0.5, 20), "hdl_cholesterol": (0.2, 5), "ldl_cholesterol": (0.2, 10),
    "triglycerides": (0.1, 20), "hemoglobin": (30, 250), "hematocrit": (10, 70),
    "wbc": (0.1, 100), "platelets": (5, 1500), "rbc": (0.5, 10),
    "glucose": (1, 40), "sodium": (100, 180), "potassium": (1.5, 8),
    "chloride": (70, 130), "bicarbonate": (5, 45), "co2": (5, 45),
    "calcium": (1.0, 4.0), "magnesium": (0.3, 3.0), "phosphorus": (0.3, 3.0),
    "bun": (0.5, 40), "alt": (0, 2000), "ast": (0, 2000), "alp": (0, 3000),
    "ggt": (0, 3000), "bilirubin_total": (0, 500), "bilirubin_direct": (0, 300),
    "ck": (0, 30000), "ldh": (0, 5000), "protein_total": (20, 120),
    "globulin": (5, 60), "crp": (0, 500), "egfr": (1, 200),
    "neutrophils_abs": (0, 80), "lymphocytes_abs": (0, 30),
    "eosinophils_abs": (0, 10), "monocytes_abs": (0, 5), "basophils_abs": (0, 2),
    "neutrophils_pct": (0, 100), "lymphocytes_pct": (0, 100), "monocytes_pct": (0, 100),
    "eosinophils_pct": (0, 100), "basophils_pct": (0, 100),
    "mcv": (40, 120), "mch": (15, 45), "mchc": (150, 450), "rdw": (5, 40),
    "pt": (5, 60), "ptt": (10, 120), "inr": (0.5, 15), "hba1c": (2, 20),
}
