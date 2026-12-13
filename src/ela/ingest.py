"""Dades d'un hospital (CSV o XLSX, en català, castellà o anglès) -> Contracte A.

    visits = load_hospital("visites.csv")                       # sinònims automàtics
    visits = load_hospital("visites.xlsx", mapping="map.yaml")  # {columna_meva: variable_estandard}

Retorna el mateix que `proact.build_visits`: una fila per visita, llesta per a `features.prepare_visits`.

- Format llarg (una fila per visita) o ample (una fila per pacient, columnes amb sufix _v1, _v2 o _1, _2).
- Temps: dates, o dies relatius (tots amb el mateix origen per pacient). Amb dates, el dia 0 és la
  primera visita del pacient.
- PEG i VNI: les dates es converteixen en les marques que llegeix `features.event_times`
  (`gastrostomy` i ítem 12 <= 3 a partir d'aquell dia), i així les etiquetes surten com a PRO-ACT.

PRIVACITAT: els informes, avisos i errors només contenen noms de columnes i recomptes, mai valors.
"""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from contextvars import ContextVar
from pathlib import Path

import numpy as np
import pandas as pd

from .alsfrs import ITEMS, add_scores
from .proact import DAYS_PER_MONTH, _attach_previous

# Qui vulgui l'informe com a dades (l'app) hi posa un dict abans de cridar `load_hospital`: l'omple amb
# format, mapping, ignored, missing i warnings. És per context: dues peticions alhora no es barregen.
REPORT: ContextVar[dict | None] = ContextVar("ingest_report", default=None)


class IngestError(ValueError):
    """El fitxer o el mapatge no serveixen. El missatge es pot ensenyar: no conté mai valors."""


def _say(msg: str) -> None:
    print(msg)
    r = REPORT.get()
    if r is not None and "AVÍS: " in msg:
        r.setdefault("warnings", []).append(msg.split("AVÍS: ", 1)[1])


# ------------------------------------------------------------------ sinònims
# Sense accents ni majúscules i amb "_" entre paraules (vegeu `_norm`). Si dues columnes del fitxer
# encaixen amb la mateixa variable, guanya la que surt abans a la llista.
SYNONYMS: dict[str, list[str]] = {
    "subject_id": ["subject_id", "patient_id", "id_pacient", "id_paciente", "codi_pacient", "codigo_paciente",
                   "pacient_id", "paciente_id", "nhc", "num_historia", "historia_clinica", "pacient", "paciente",
                   "patient", "subject", "codi", "codigo", "id"],
    "visit_date": ["visit_date", "data_visita", "fecha_visita", "data_de_visita", "fecha_de_visita",
                   "data_de_la_visita", "fecha_de_la_visita", "date_of_visit", "dia_visita", "visit_day",
                   "dies_visita", "dias_visita", "days", "dies", "dias", "delta_days",
                   "fecha", "data", "date"],
    "onset_date": ["onset_date", "symptom_onset_date", "symptom_onset", "date_of_onset", "data_inici",
                   "fecha_inicio", "data_inici_simptomes", "fecha_inicio_sintomas", "data_d_inici",
                   "data_inici_dels_simptomes", "fecha_de_inicio", "fecha_inicio_de_sintomas", "inici_simptomes",
                   "inicio_sintomas", "data_primer_simptoma", "fecha_primer_sintoma", "onset_days", "onset_delta",
                   "dies_inici", "dias_inicio"],
    "diagnosis_date": ["diagnosis_date", "date_of_diagnosis", "data_diagnostic", "fecha_diagnostico",
                       "data_de_diagnostic", "fecha_de_diagnostico", "data_del_diagnostic", "fecha_del_diagnostico",
                       "diagnostic", "diagnostico", "diagnosis", "data_dx", "fecha_dx", "diagnosis_days",
                       "diagnosis_delta", "dies_diagnostic", "dias_diagnostico"],
    "q5b": ["q5b", "alsfrs_5b", "item_5b", "q5b_cutting_with_gastrostomy"],
    "fvc_pct": ["fvc_pct", "fvc", "cvf", "cvf_pct", "fvc_percent", "capacitat_vital_forcada", "capacidad_vital_forzada",
                "capacitat_vital", "capacidad_vital", "forced_vital_capacity", "vital_capacity"],
    "weight_kg": ["weight_kg", "pes", "peso", "weight", "pes_corporal", "peso_corporal", "body_weight"],
    "height_cm": ["height_cm", "alcada", "altura", "talla", "height", "estatura"],
    "age": ["age", "edat", "edad"],
    "sex": ["sex", "sexe", "sexo", "gender", "genere", "genero"],
    "site_of_onset": ["site_of_onset", "onset_site", "lloc_inici", "lloc_d_inici", "lugar_inicio", "lugar_de_inicio",
                      "forma_inici", "forma_d_inici", "forma_inicio", "forma_de_inicio", "tipus_inici",
                      "tipo_inicio", "regio_inici", "region_inicio", "bulbar_onset", "inici_bulbar", "inicio_bulbar"],
    "peg_date": ["peg_date", "data_peg", "fecha_peg", "data_de_peg", "fecha_de_peg", "data_gastrostomia",
                 "fecha_gastrostomia", "data_de_gastrostomia", "fecha_de_gastrostomia", "gastrostomy_date",
                 "date_of_gastrostomy", "dies_peg", "dias_peg", "peg_days"],
    "niv_date": ["niv_date", "data_vni", "fecha_vni", "data_de_vni", "fecha_de_vni", "data_inici_vni",
                 "fecha_inicio_vni", "data_vmni", "fecha_vmni", "data_ventilacio", "fecha_ventilacion", "bipap_date",
                 "dies_vni", "dias_vni", "niv_days"],
    "death_date": ["death_date", "date_of_death", "data_mort", "fecha_muerte", "data_de_mort", "fecha_de_muerte",
                   "data_defuncio", "fecha_defuncion", "data_exitus", "fecha_exitus", "fecha_fallecimiento",
                   "death_days", "dies_mort", "dias_muerte"],
}
# Nom de cada ítem de l'ALSFRS-R; també s'accepten pel número (q1, item1, alsfrs_1...), vegeu `_item`
ITEM_NAMES: list[list[str]] = [
    ["speech", "parla", "habla", "llenguatge", "lenguaje"],
    ["salivation", "salivacio", "salivacion", "sialorrea"],
    ["swallowing", "deglucio", "deglucion"],
    ["handwriting", "escriptura", "escritura"],
    ["cutting", "tallar_menjar", "tallar", "cortar_comida", "cortar_alimentos", "cortar", "cutting_food",
     "cutting_without_gastrostomy"],
    ["dressing", "vestir_se", "vestir", "vestirse", "vestirse_e_higiene", "vestir_se_i_higiene", "vestido_e_higiene",
     "vestido", "higiene", "dressing_and_hygiene"],
    ["turning", "girar_se_al_llit", "girar_se", "girarse_en_la_cama", "girarse", "turning_in_bed"],
    ["walking", "caminar", "marxa", "marcha", "andar"],
    ["stairs", "pujar_escales", "escales", "subir_escaleras", "escaleras", "climbing_stairs"],
    ["dyspnea", "dispnea", "disnea"],
    ["orthopnea", "ortopnea"],
    ["resp_insufficiency", "insuficiencia_respiratoria", "respiratory_insufficiency"],
]
REQUIRED = ["subject_id", "visit_date", *ITEMS]
OPTIONAL = {  # variable opcional -> què passa si no hi és
    "onset_date": "sense inici de símptomes no hi ha months_from_onset i les visites NO serveixen per entrenar",
    "diagnosis_date": "el retard diagnòstic quedarà buit", "fvc_pct": "la FVC quedarà buida",
    "weight_kg": "el canvi de pes i l'IMC quedaran buits", "height_cm": "l'IMC quedarà buit",
    "age": "l'edat quedarà buida", "sex": "el sexe quedarà buit", "site_of_onset": "el lloc d'inici quedarà buit",
    "peg_date": "la PEG només es detectarà per l'ítem 3 <= 1 (o l'ítem 5b)",
    "niv_date": "la VNI només es detectarà per l'ítem 12 <= 3",
    "death_date": "cap pacient constarà com a mort",
}
PATIENT_VARS = ["onset_date", "diagnosis_date", "height_cm", "age", "sex", "site_of_onset",
                "peg_date", "niv_date", "death_date"]
STANDARD = [*REQUIRED, "q5b", *OPTIONAL]
IGNORE = "ignorar"                     # al mapping: {columna: ignorar} evita que s'agafi per sinònim
_UNITS = re.compile(r"_(kg|cm|pct|percent|percentatge|porcentaje|anys|anos|years|dies|dias|days)$")
_SUFFIX = re.compile(r"^(.+?)_?(?:(v|visita|visit|vis)_?|_)0*(\d{1,2})$")
_NA = ["", "na", "n/a", "nan", "nd", "n/d", "s/d", "-", "--", "null", "none", "nat", "sense dada", "sin dato", "#n/a"]


def _norm(name: object) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def _item(n: str) -> str | None:
    """'q1', 'item_01', 'alsfrs_r_1', 'q1_speech', 'parla'... -> ítem canònic."""
    for item, names in zip(ITEMS, ITEM_NAMES):
        if n == item or n in names:
            return item
    m = re.match(r"^(?:alsfrs_?r?|items?|pregunta|q|p)_?0*(\d{1,2})(a?)(?:_(.+))?$", n)
    if m and 1 <= int(m[1]) <= 12 and (not m[2] or int(m[1]) == 5):
        k = int(m[1]) - 1
        # 'q10_respiratory' (ALSFRS antic) no és l'ítem 10 de l'ALSFRS-R: el nom ha de quadrar
        return ITEMS[k] if m[3] is None or m[3] in ITEM_NAMES[k] else None
    m = re.match(r"^r_?([123])(?:_(.+))?$", n)                  # PRO-ACT: R_1, R_2, R_3 = ítems 10-12
    if m:
        k = 8 + int(m[1])
        return ITEMS[k] if m[2] is None or m[2] in ITEM_NAMES[k] else None
    return None


_LOOKUP = {s.replace("_", ""): (var, i) for var, syn in SYNONYMS.items() for i, s in enumerate(syn)}


def _synonym(n: str) -> tuple[str, int] | None:
    """Nom normalitzat -> (variable estàndard, prioritat) o None."""
    for cand in dict.fromkeys([n, _UNITS.sub("", n)]):
        if (item := _item(cand)) is not None:
            return item, 0
        if (hit := _LOOKUP.get(cand.replace("_", ""))) is not None:
            return hit
    return None


# ------------------------------------------------------------------ lectura
def _read_csv(path: Path) -> pd.DataFrame:
    raw = path.read_bytes()
    try:
        text, enc = raw.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        text, enc = raw.decode("latin-1"), "latin-1"
    # La capçalera no té decimals: el separador és el que la parteix en més columnes
    header = next((line for line in text.splitlines() if line.strip()), "")
    sep = max(";\t,", key=lambda s: len(next(csv.reader([header], delimiter=s), [])))
    _say(f"[ingest] CSV: separador {'tabulador' if sep == chr(9) else repr(sep)}, codificació {enc}")
    return pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False, skipinitialspace=True)


def _read(path: Path) -> pd.DataFrame:
    ext = path.suffix.lower()
    if ext == ".csv":
        df = _read_csv(path)
    elif ext == ".xlsx":
        sheets = pd.read_excel(path, sheet_name=None, dtype=str, keep_default_na=False)
        df = next(iter(sheets.values()))
        if len(sheets) > 1:
            _say(f"[ingest] AVÍS: el fitxer té {len(sheets)} fulls; només es llegeix el primer")
    else:
        raise IngestError(f"Format no admès: '{ext}'. Cal un fitxer .csv o .xlsx")
    df.columns = [str(c).strip() for c in df.columns]
    df = df.apply(lambda s: s.astype(str).str.strip())
    df = df.mask(df.apply(lambda s: s.str.lower().isin(_NA)))
    return df.dropna(how="all").reset_index(drop=True)


def _read_mapping(mapping: str | Path | dict | None) -> dict[str, str]:
    """{columna normalitzada: variable estàndard}. El valor pot ser també un sinònim ('pes', 'fvc')."""
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        text = Path(mapping).read_text(encoding="utf-8")
        if Path(mapping).suffix.lower() == ".json":
            mapping = json.loads(text)
        else:
            try:
                import yaml
            except ImportError as e:
                raise ImportError("Per llegir el mapatge en YAML cal `pip install pyyaml`; "
                                  "també el pots passar en JSON") from e
            mapping = yaml.safe_load(text)
        if not isinstance(mapping, dict):
            raise IngestError("El mapatge ha de ser una llista de parelles columna_meva: variable_estandard")
    out = {}
    for col, var in mapping.items():
        v = _norm(var if var is not None else IGNORE)
        hit = v if v in STANDARD or v == IGNORE else (_synonym(v) or (None,))[0]
        if hit is None:
            raise IngestError(f"Mapatge: '{var}' no és cap variable estàndard. Vàlides: {', '.join(STANDARD)}, {IGNORE}")
        out[_norm(col)] = hit
    return out


# ------------------------------------------------------------------ mapatge de columnes
def _resolve(columns: list[str], mapping: dict[str, str]) -> tuple[pd.DataFrame, bool]:
    """Taula (col, var, visit, prio, via) amb les columnes reconegudes, i si el format és ample."""
    rows, used = [], set()
    for col in columns:
        n = _norm(col)
        m = _SUFFIX.match(n)
        base, visit = (m[1], int(m[3])) if m else (n, None)
        if n in mapping:
            rows.append((col, mapping[n], visit, -1, "mapatge")); used.add(n)
        elif (hit := _synonym(n)) is not None:
            rows.append((col, hit[0], None, hit[1], "sinònim"))
        elif m and base in mapping:
            rows.append((col, mapping[base], visit, -1, "mapatge")); used.add(base)
        elif m and (hit := _synonym(base)) is not None:
            rows.append((col, hit[0], visit, hit[1], "sinònim"))
    if unused := len(set(mapping) - used):
        _say(f"[ingest] AVÍS: {unused} columnes del mapatge no són al fitxer: {sorted(set(mapping) - used)}")
    t = pd.DataFrame(rows, columns=["col", "var", "visit", "prio", "via"])
    t = t[t["var"] != IGNORE]
    # Ample: la data de visita (o, si no es reconeix, els ítems) només surt amb sufix de visita
    key = t[t["var"] == "visit_date"]
    if key.empty:
        key = t[t["var"].isin(ITEMS)]
    wide = bool(len(key)) and bool(key["visit"].notna().all())
    if not wide:     # llarg: una columna amb sufix (pes_2) no és cap variable, si no ho diu el mapatge
        t = t[t["visit"].isna() | (t["via"] == "mapatge")].assign(visit=None)
    else:            # una sola columna amb sufix posada pel mapatge (p.ex. talla_1) val per a tot el pacient
        alone = t.groupby("var")["col"].transform("size").eq(1) & t["via"].eq("mapatge") & ~t["var"].isin(ITEMS)
        t.loc[alone & t["var"].ne("visit_date"), "visit"] = None
        per_visit = t["var"].isin(t.loc[t["visit"].notna(), "var"])          # 'pes' i 'pes_v1': mana la de visita
        t = t[~(per_visit & t["visit"].isna())]
    return t, wide


def _choose(t: pd.DataFrame) -> pd.DataFrame:
    """Una sola columna per (variable, visita): primer el mapatge, després el sinònim més específic."""
    t = t.assign(_v=pd.to_numeric(t["visit"]).fillna(-1)).sort_values("prio", kind="stable")
    dup = t.duplicated(["var", "_v"])
    for var, g in t[dup].groupby("var"):
        _say(f"[ingest] AVÍS: més d'una columna per a {var}; s'ignoren {list(g['col'])}")
    return t[~dup]


def _group(cols: list[str]) -> list[tuple[str, int]]:
    """Columnes repetides per visita (pes_v1, pes_v2...) -> un sol nom, el que cal posar al mapatge."""
    bases = {c: (m[1] if (m := _SUFFIX.match(_norm(c))) else None) for c in cols}
    n = pd.Series([b for b in bases.values() if b]).value_counts()
    out: dict[str, int] = {}
    for c, b in bases.items():
        name = b if b and n[b] > 1 and _item(_norm(c)) is None else c
        out[name] = out.get(name, 0) + 1
    return list(out.items())


def _fill_report(columns: list[str], t: pd.DataFrame, wide: bool) -> None:
    r, found = REPORT.get(), set(t["var"])
    if r is None or not found:           # sense cap columna reconeguda, els "noms" podrien ser dades
        return
    r["format"] = "wide" if wide else "long"
    r["mapping"] = [{"column": name, "n_columns": n, "variable": var, "manual": bool((g["via"] == "mapatge").any())}
                    for var in STANDARD if len(g := t[t["var"] == var]) for name, n in _group(list(g["col"]))]
    r["ignored"] = [{"column": name, "n_columns": n} for name, n in _group([c for c in columns if c not in set(t["col"])])]
    r["missing"] = [v for v in REQUIRED if v not in found]


def _report(columns: list[str], t: pd.DataFrame, wide: bool) -> None:
    _say(f"[ingest] format {'AMPLE (una fila per pacient)' if wide else 'LLARG (una fila per visita)'}")
    _say("[ingest] mapatge de columnes:")
    for var in STANDARD:
        g = t[t["var"] == var].sort_values("_v")
        if len(g):
            names = g["col"].iloc[0] if len(g) == 1 else f"{g['col'].iloc[0]} … {g['col'].iloc[-1]} ({len(g)} columnes)"
            _say(f"    {names} -> {var}" + (" (mapatge)" if (g["via"] == "mapatge").any() else ""))
    ignored = [c for c in columns if c not in set(t["col"])]
    _say(f"[ingest] columnes ignorades ({len(ignored)}): {', '.join(ignored) or 'cap'}")


def _check(columns: list[str], t: pd.DataFrame) -> None:
    found = set(t["var"])
    missing = [v for v in REQUIRED if v not in found]
    if missing:
        if not found:    # sense capçalera, els "noms" serien dades de pacients: no els mostrem
            raise IngestError(f"No reconec cap de les {len(columns)} columnes del fitxer. "
                             "La primera fila ha de tenir els noms de les columnes; si ja els té, passa un mapping.")
        raise IngestError(f"Falten variables obligatòries: {', '.join(missing)}.\n"
                         f"Columnes trobades al fitxer: {', '.join(columns)}.\n"
                         "Passa un mapping (YAML o JSON) {columna_meva: variable_estandard} per indicar quines són.")
    for var, effect in OPTIONAL.items():
        if var not in found:
            _say(f"[ingest] AVÍS: falta {var} (opcional): {effect}")


def _to_long(df: pd.DataFrame, t: pd.DataFrame, wide: bool) -> pd.DataFrame:
    static = t[t["visit"].isna()]
    base = df[static["col"]].set_axis(static["var"], axis=1)
    if not wide:
        return base.copy()
    parts = []
    for n, g in t[t["visit"].notna()].groupby("visit"):
        block = df[g["col"]].set_axis(g["var"], axis=1)
        parts.append(pd.concat([base, block], axis=1)[block.notna().any(axis=1)])   # visites buides, fora
    return pd.concat(parts, ignore_index=True)


# ------------------------------------------------------------------ valors
def _number(s: pd.Series) -> pd.Series:
    """Text -> número. Decimals amb coma o punt; si hi ha tots dos, l'últim és el decimal."""
    x = s.astype("string").str.replace(r"[\s%]", "", regex=True)
    both = x.str.contains(",", na=False) & x.str.contains(".", regex=False, na=False)
    comma_last = x.str.rfind(",") > x.str.rfind(".")
    x = x.mask(both & comma_last, x.str.replace(".", "", regex=False))
    x = x.mask(both & ~comma_last, x.str.replace(",", "", regex=False))
    return pd.to_numeric(x.str.replace(",", ".", regex=False), errors="coerce").astype(float)


def _lost(var: str, before: pd.Series, after: pd.Series, why: str) -> None:
    if n := int((before.notna() & after.isna()).sum()):
        _say(f"[ingest] AVÍS: {var}: {n} valors {why}; queden buits")


def _time(s: pd.Series, var: str) -> tuple[pd.Series, str]:
    """(sèrie, 'data' o 'dies' o 'buit'). Accepta dates ISO, dia/mes/any, dates d'Excel i dies relatius."""
    num = _number(s)
    if not s.notna().any():
        return num, "buit"
    if num.notna().sum() >= 0.5 * s.notna().sum():
        med = num.median()
        if med > 19_000_000:                                              # 20240315
            out, kind = pd.to_datetime(num.astype("Int64").astype("string"), format="%Y%m%d", errors="coerce"), "data"
        elif med > 20_000:                                                # número de sèrie d'Excel
            out, kind = pd.Timestamp("1899-12-30") + pd.to_timedelta(num, unit="D"), "data"
        else:
            out, kind = num, "dies"
    else:
        x, kind = s.astype("string"), "data"
        iso = x.str.match(r"^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", na=False)
        out = pd.to_datetime(x.str[:10].where(iso).str.replace(r"[/.]", "-", regex=True), errors="coerce")
        parts = x.where(~iso).str.extract(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)").astype(float)
        day, month = parts[0], parts[1]
        if (month > 12).any() and not (day > 12).any():
            _say(f"[ingest] AVÍS: {var}: les dates semblen mes/dia/any; es llegeixen així")
            day, month = month, day
        year = parts[2].where(parts[2] >= 100, parts[2] + 2000)
        out = out.fillna(pd.to_datetime(pd.DataFrame({"year": year, "month": month, "day": day}), errors="coerce"))
    _lost(var, s, out, "no són una data ni un nombre de dies vàlids")
    return out, kind


def _days(v: pd.DataFrame) -> pd.DataFrame:
    """Dates i dies relatius -> dies des d'un origen comú per pacient (amb dates, la primera visita)."""
    visit, kind = _time(v["visit_date"], "visit_date")
    ids = v["subject_id"]
    origin = visit.groupby(ids).transform("min") if kind == "data" else None
    out = pd.DataFrame(index=v.index)
    for var, name in [("visit_date", "days"), ("onset_date", "onset_days"), ("diagnosis_date", "diagnosis_days"),
                      ("peg_date", "peg_days"), ("niv_date", "niv_days"), ("death_date", "death_days")]:
        if var not in v:
            out[name] = np.nan
            continue
        t, k = (visit, kind) if var == "visit_date" else _time(v[var], var)
        if k not in (kind, "buit"):
            raise IngestError(f"{var} està en {'dates' if k == 'data' else 'dies relatius'} i visit_date en "
                             f"{'dates' if kind == 'data' else 'dies relatius'}: han d'anar en el mateix format")
        out[name] = (t - origin).dt.days.astype(float) if k == "data" else t.astype(float)
    # El que és del pacient pot sortir en una sola fila: val per a totes (PEG i VNI: la primera data)
    for c in out.columns.drop("days"):
        out[c] = out[c].groupby(ids).transform("min" if c in ("peg_days", "niv_days") else "first")
    return out


def _sex(s: pd.Series) -> pd.Series:
    """Male/Female. 'M' és mujer si al fitxer hi ha 'H' (H/M) i male si hi ha 'F' (M/F)."""
    x = s.map(_norm, na_action="ignore")
    out = x.map({"h": "Male", "home": "Male", "hombre": "Male", "male": "Male", "masculi": "Male",
                 "masculino": "Male", "masc": "Male", "varon": "Male", "v": "Male", "man": "Male",
                 "f": "Female", "d": "Female", "dona": "Female", "mujer": "Female", "female": "Female",
                 "femeni": "Female", "femenino": "Female", "fem": "Female", "woman": "Female"})
    has = set(x.dropna())
    as_female, as_male = bool(has & {"h", "v"}), bool(has & {"f", "d"})
    if "m" in has:
        if as_female != as_male:
            out = out.mask(x.eq("m"), "Female" if as_female else "Male")
        else:
            _say("[ingest] AVÍS: sex: 'M' és ambigu (male o mujer?) i queda buit; escriu-ho sencer o en H/M o M/F")
    _lost("sex", s.where(x.ne("m")), out.where(x.ne("m")), "no reconeguts")
    return out


def _site(s: pd.Series, col: str) -> pd.Series:
    x = s.map(_norm, na_action="ignore").astype("string")
    if "bulbar" in _norm(col):                               # columna sí/no ('inici_bulbar')
        x = x.replace({"si": "bulbar", "yes": "bulbar", "1": "bulbar", "true": "bulbar",
                       "no": "limb", "0": "limb", "false": "limb"})
    limb = x.str.contains(r"spin|limb|extremi|medul|bra[cz]|cam[ae]s|pierna|^no_bulb|arm|leg|lumb|cervic", na=False)
    bulbar = x.str.contains("bulb", na=False) & ~x.str.startswith("no_", na=False)
    out = pd.Series(np.where(bulbar, "Onset: Bulbar", np.where(limb, "Onset: Limb", None)), index=s.index, dtype=object)
    _lost("site_of_onset", s, out, "que no són bulbar ni espinal")
    return out


def _measure(v: pd.DataFrame, var: str, lo: float, hi: float) -> pd.Series:
    if var not in v:
        return pd.Series(np.nan, index=v.index)
    x = _number(v[var])
    med = x.median()
    if var == "fvc_pct" and med < 1.5:
        _say("[ingest] AVÍS: fvc_pct sembla una fracció (0-1); es multiplica per 100")
        x = x * 100
    elif var == "fvc_pct" and med < 10:
        _say("[ingest] AVÍS: fvc_pct sembla en litres i cal el % del valor teòric; no es fa servir")
        return pd.Series(np.nan, index=v.index)
    if var == "height_cm":
        x = x.where(~(x < 3), x * 100)                       # metres
    out = x.where(x.between(lo, hi))
    _lost(var, v[var], out, f"no numèrics o fora de {lo:g}-{hi:g}")
    return out


# ------------------------------------------------------------------ funció principal
def load_hospital(path: str | Path, mapping: str | Path | dict | None = None) -> pd.DataFrame:
    """Llegeix el fitxer d'un hospital i el retorna en el format de `proact.build_visits`."""
    df = _read(Path(path))
    columns = list(df.columns)
    t, wide = _resolve(columns, _read_mapping(mapping))
    t = _choose(t)
    _fill_report(columns, t, wide)
    _check(columns, t)
    _report(columns, t, wide)
    v = _to_long(df, t, wide)
    site_col = next(iter(t.loc[t["var"] == "site_of_onset", "col"]), "")

    n = len(v)
    v = v[v["subject_id"].notna()].reset_index(drop=True)
    out = pd.concat([v[["subject_id"]].astype({"subject_id": object}), _days(v)], axis=1)
    ids = out["subject_id"]
    for c in ITEMS:
        x = _number(v[c])
        out[c] = x.where(x.isin(range(5)))
        _lost(c, v[c], out[c], "que no són 0-4")
    for var, f in {"sex": _sex, "site_of_onset": lambda s: _site(s, site_col)}.items():
        out[var] = f(v[var]).groupby(ids).transform("first") if var in v else None
    out["age"] = _measure(v, "age", 15, 110).groupby(ids).transform("first")
    out["fvc_pct"] = _measure(v, "fvc_pct", 5, 200)
    out["weight_kg"] = _measure(v, "weight_kg", 25, 250)
    out["height_cm"] = _measure(v, "height_cm", 120, 220).groupby(ids).transform("first")

    # Gastrostomia: com a PRO-ACT, 5b respost sense 5a; i, a més, la data de PEG
    out["gastrostomy"] = out["days"] >= out["peg_days"]
    if "q5b" in v:
        q5b = _number(v["q5b"]).where(lambda x: x.isin(range(5)))
        out["gastrostomy"] |= q5b.notna() & out["q5_cutting"].isna()
        out["q5_cutting"] = out["q5_cutting"].fillna(q5b)
    # VNI: ítem 12 <= 3 ("fa servir BiPAP") a partir de la data. Si ja és més baix, es respecta
    on_niv = out["days"] >= out["niv_days"]
    q12 = "q12_resp_insufficiency"
    out[q12] = out[q12].mask(on_niv, out[q12].clip(upper=3).fillna(3))

    out = out[out["days"].notna()]
    if n > len(out):
        _say(f"[ingest] AVÍS: {n - len(out)} files sense pacient o sense data de visita, excloses")
    out = out.sort_values(["subject_id", "days"], kind="stable")
    if dup := int(out.duplicated(["subject_id", "days"]).sum()):
        _say(f"[ingest] AVÍS: {dup} visites repetides (mateix pacient i dia); es queda la primera")
        out = out.drop_duplicates(["subject_id", "days"])
    # FVC i pes valen fins a 3 mesos enrere, també si són d'una visita sense ALSFRS-R (com a PRO-ACT)
    meas = out[["subject_id", "days", "fvc_pct", "weight_kg"]].copy()
    out["is_alsfrs_r"] = out[["q10_dyspnea", "q11_orthopnea", q12]].notna().all(axis=1)
    if incomplete := int((~out["is_alsfrs_r"]).sum()):
        _say(f"[ingest] AVÍS: {incomplete} visites sense els ítems 10-12, excloses (com a PRO-ACT)")
    out = out[out["is_alsfrs_r"]].drop(columns=["fvc_pct", "weight_kg"]).reset_index(drop=True)
    if out.empty:
        raise IngestError("No queda cap visita vàlida: cal pacient, data de visita i els ítems 10-12 de l'ALSFRS-R")
    for c in ("fvc_pct", "weight_kg"):
        out = _attach_previous(out, meas, c)
    first_w = meas.dropna(subset=["weight_kg"]).groupby("subject_id")["weight_kg"].first()
    base_w = out["subject_id"].map(first_w).astype(float)
    out["weight_change_pct"] = (out["weight_kg"] - base_w) / base_w * 100
    out["bmi"] = out["weight_kg"] / (out["height_cm"] / 100) ** 2

    out["died"] = out["death_days"].notna()
    for name, c in [("months_from_onset", "days"), ("death_months_from_onset", "death_days"),
                    ("gastrostomy_months_from_onset", "peg_days")]:
        out[name] = (out[c] - out["onset_days"]) / DAYS_PER_MONTH

    last = out.groupby("subject_id")["days"].transform("max")
    per = out.drop_duplicates("subject_id")
    for label, bad in [("sense data d'inici de símptomes: no serviran per entrenar", per["onset_days"].isna()),
                       ("amb l'inici de símptomes posterior a la primera visita", per["onset_days"] > per["days"]),
                       ("amb la mort anterior a l'última visita", per["death_days"] < last[per.index]),
                       ("amb la VNI posterior a l'última visita: cap visita la mostra i no compta",
                        per["niv_days"] > last[per.index])]:
        if bad.any():
            _say(f"[ingest] AVÍS: {int(bad.sum())} pacients {label}")
    out = add_scores(out.drop(columns=["peg_days", "niv_days", "height_cm"]))
    _say(f"[ingest] resultat: {len(out)} visites de {out['subject_id'].nunique()} pacients")
    return out.sort_values(["subject_id", "months_from_onset"]).reset_index(drop=True)
