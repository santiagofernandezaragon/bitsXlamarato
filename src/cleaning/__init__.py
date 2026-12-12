"""Pipeline modular de neteja de les dades PRO-ACT (bitsXlaMarató 2026).

Registre de parsers: una funció per cada un dels 17 CSV F_PROACT_*.csv.
Cada parser llegeix el CSV, normalitza els noms de columna a snake_case i
retorna un DataFrame tidy amb subject_id (int) i, quan aplica, delta_days /
delta_months.
"""

from .parsers import PARSERS, parse_all  # noqa: F401
