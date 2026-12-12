"""Rutes del projecte. Tot el codi llegeix les dades des d'aquí."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
RAW = DATA / "raw"
PROACT_DIR = RAW / "proact"
PROACT_RAW_FILES = ROOT / "datasets"              # CSV originals de PRO-ACT (F_PROACT_*.csv)
PROACT_PROCESSED_DIR = DATA / "proact_processed"   # exportació netejada (dades per defecte)
VOC_ALS_DIR = RAW / "voc_als"
PROCESSED = DATA / "processed"
REPORTS = ROOT / "reports"
FIGURES = REPORTS / "figures"
MODELS = ROOT / "models"

RANDOM_STATE = 42
