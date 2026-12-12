"""Els valors que falten identifiquen l'assaig? Prevalença de PEG segons si una variable falta.

Ús:
    python scripts/check_missing.py --processed DIR
    python scripts/check_missing.py --synthetic

NOMÉS imprimeix recomptes agregats i no escriu cap fitxer. Els grups de menys de 5 pacients surten
com a "<5", sense prevalença. La cohort és la del model estàtic: pacients sense PEG a la primera
visita i amb el desenllaç a H mesos conegut.
"""
import argparse
from pathlib import Path

import pandas as pd

from ela import risk
from ela.config import RAW
from ela.features import prepare_visits
from ela.proact import build_visits_processed

VARIABLES = ["diagnostic_delay_months", "fvc_pct", "weight_change_pct"]
SOURCES = ["alsfrs_q5b", "adverse_event", "both", "cap registrada"]
MIN_CELL = 5


def count(n: int) -> str:
    return f"<{MIN_CELL}" if 0 < n < MIN_CELL else str(n)


def table(cohort: pd.DataFrame, variable: str) -> pd.DataFrame:
    """Files: total i cada gast_source, amb la variable que falta o present."""
    rows = []
    for source in ["tots", *SOURCES]:
        group = cohort if source == "tots" else cohort[cohort["gast_source"] == source]
        for label, missing in (("falta", True), ("present", False)):
            g = group[group[variable].isna() == missing]
            n, peg = len(g), int(g["target"].sum())
            hidden = 0 < n < MIN_CELL or 0 < peg < MIN_CELL or 0 < n - peg < MIN_CELL
            rows.append({"gast_source": source, variable: label, "pacients": count(n),
                         "% del grup": "–" if not len(group) or 0 < n < MIN_CELL or 0 < len(group) - n < MIN_CELL
                         else f"{n / len(group):.0%}",
                         "prevalença PEG": "–" if not n or hidden else f"{peg / n:.1%}"})
    return pd.DataFrame(rows)


def q5b_label_check(cohort: pd.DataFrame, visits: pd.DataFrame, subjects: pd.DataFrame) -> pd.DataFrame:
    """Les PEG que venen del 5b semblen reals? Mira la visita on apareix el primer 5b.

    El 5a i el 5b són excloents: qui té gastrostomia només respon el 5b. Si a la mateixa visita també
    hi ha el 5a, l'assaig omplia totes dues caselles i el 5b NO indica gastrostomia. Altres senyals
    d'etiqueta falsa: data just al dia 0 (els 5b del cribratge, amb dia < 0, es descarten) i
    deglució gairebé normal (ítem 3 >= 3).
    """
    peg = cohort[cohort["target"].eq(1) & cohort["gast_source"].eq("alsfrs_q5b")]
    peg = peg.assign(days=peg["subject_id"].map(subjects["gast_time"]))
    at = peg.merge(visits[["subject_id", "days", "q5_cutting", "q3_swallowing"]], on=["subject_id", "days"])

    def pct(flag: pd.Series) -> str:
        n, k = len(flag), int(flag.sum())
        if n < MIN_CELL:
            return "–"
        if 0 < k < MIN_CELL:                                 # gairebé 0 % o 100 %: només una fita
            return f"<{MIN_CELL / n:.0%}"
        return f">{1 - MIN_CELL / n:.0%}" if 0 < n - k < MIN_CELL else f"{k / n:.0%}"

    missing = at["diagnostic_delay_months"].isna()
    return pd.DataFrame([{"retard diagnòstic": name, "PEG per 5b": count(len(g)),
                          "5a també omplert": pct(g["q5_cutting"].notna()),
                          "data = dia 0": pct(g["days"].eq(0)),
                          "ítem 3 >= 3": pct(g["q3_swallowing"].ge(3))}
                         for name, g in (("tots", at), ("falta", at[missing]), ("present", at[~missing]))])


def main() -> None:
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--processed", type=Path, metavar="DIR")
    src.add_argument("--synthetic", action="store_true")
    ap.add_argument("--horizon", type=float, default=6)
    args = ap.parse_args()
    base = args.processed
    if args.synthetic:
        from ela.synthetic import write_processed
        base = write_processed(RAW / "proact_clean_synthetic", n=1500)

    visits = prepare_visits(build_visits_processed(
        base, verbose=False, raw_dirs=() if args.synthetic else None))
    cohort = risk.build_dataset(visits, "peg", args.horizon, features=VARIABLES)
    subjects = pd.read_csv(base / "subjects.csv",
                           usecols=["subject_id", "gast_source", "gast_time"]).set_index("subject_id")
    cohort["gast_source"] = cohort["subject_id"].map(subjects["gast_source"]).fillna("cap registrada")

    n_all = visits["subject_id"].nunique()
    no_delay = visits.groupby("subject_id")["diagnostic_delay_months"].count().eq(0).sum()
    print(f"Pacients amb ALSFRS-R: {n_all}; sense diagnostic_delay_months: {count(int(no_delay))} "
          f"({no_delay / n_all:.0%})")
    print(f"Cohort de PEG a {args.horizon:g} mesos: {len(cohort)} pacients, "
          f"prevalença {cohort['target'].mean():.1%}")
    for variable in VARIABLES:
        print(f"\n{table(cohort, variable).to_string(index=False)}")
    print("\ngast_source es coneix DESPRÉS del desenllaç: la prevalença dins de cada font és alta per "
          "construcció.\nEl que cal mirar és si el '% del grup' que falta canvia molt entre alsfrs_q5b i "
          "adverse_event.\n'cap registrada' amb PEG = ítem 3 <= 1 sense gastrostomia registrada.")

    print("\n=== Les PEG que venen de l'ítem 5b són reals? (visita del primer 5b) ===")
    print(q5b_label_check(cohort, visits, subjects).to_string(index=False))
    print("Si '5a també omplert' no és gairebé 0 %, hi ha gastrostomies falses a l'etiqueta.")


if __name__ == "__main__":
    main()
