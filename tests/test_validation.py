"""Proves de la validació interna-externa i de les anàlisis de sensibilitat."""
import pytest

from ela import competing, dynamic, features, validation
from ela.features import event_times, prepare_visits
from ela.proact import build_visits
from ela.synthetic import write


@pytest.fixture(scope="module")
def visits(tmp_path_factory):
    d = write(tmp_path_factory.mktemp("proact"), n=500, seed=4)
    return prepare_visits(build_visits(d))


def test_definitions_are_restored(visits):
    official = event_times(visits)
    with validation.definitions(peg_rule=validation.PEG_RULES["només 5b"], grace=12.0):
        assert dynamic.GRACE_MONTHS == competing.GRACE_MONTHS == 12.0
        only_5b = event_times(visits)
    assert dynamic.GRACE_MONTHS == competing.GRACE_MONTHS == features.GRACE_MONTHS == 3.0
    pd_official = event_times(visits)
    assert pd_official["peg"].equals(official["peg"])
    # 'només 5b' és més estricte: mai detecta la PEG abans que la definició oficial
    both = official["peg"].notna() & only_5b["peg"].notna()
    assert (only_5b.loc[both, "peg"] >= official.loc[both, "peg"]).all()
    assert only_5b["peg"].notna().sum() <= official["peg"].notna().sum()


def test_internal_external_tests_each_onset_group(visits):
    ie = validation.internal_external(visits, "peg", 6, n_boot=20)
    assert set(ie["prova amb"]) == {"bulbar", "espinal"}
    assert {"lizio", "dynamic_logistic"} <= set(ie["model"])


def test_sensitivity_has_all_scenarios(visits):
    se = validation.sensitivity(visits, "niv", 6, n_boot=10)
    scen = set(se["escenari"])
    assert len([s for s in scen if s.startswith("etiqueta")]) == len(validation.NIV_RULES)
    assert len([s for s in scen if s.startswith("GRACE")]) == len(validation.GRACE_VALUES)


def test_grace_months_really_changes_the_labels():
    """La regla és a evaluation.horizon_labels: canviar GRACE_MONTHS hi ha d'arribar."""
    import pandas as pd
    from ela.evaluation import horizon_labels
    one = lambda x: pd.Series([x], dtype=float)      # última visita al mes 12, mort al 14, sense PEG
    known = lambda: bool(horizon_labels(one(10), one(float("nan")), one(14), one(12), 6)[1].iloc[0])
    assert known()
    with validation.definitions(grace=0.0):
        assert not known()
    assert known()
