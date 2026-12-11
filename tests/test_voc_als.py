"""Proves del carregador de VOC-ALS amb l'Excel real (se salten si no hi és)."""
import pytest

from ela.config import ROOT, VOC_ALS_DIR

HAS_XLSX = any(VOC_ALS_DIR.glob("*.xlsx")) or (ROOT / "VOC-ALS.xlsx").exists()
pytestmark = pytest.mark.skipif(not HAS_XLSX, reason="VOC-ALS.xlsx no descarregat")


def test_metadata_shape_and_targets():
    from ela.voc_als import acoustic_columns, add_targets, load_metadata
    df = add_targets(load_metadata(verbose=False))
    assert df["is_als"].sum() == 102 and (~df["is_als"]).sum() == 51
    assert df["subject_id"].is_unique
    assert df[acoustic_columns()].notna().all().all()
    assert set(df.loc[~df["is_als"], "speech_target"]) == {5}


def test_our_kings_staging_matches_clinicians():
    from ela.alsfrs import add_scores
    from ela.staging import add_stages
    from ela.voc_als import load_metadata
    als = load_metadata(verbose=False).query("is_als")
    st = add_stages(add_scores(als))
    assert (st["alsfrs_r_total"] == st["alsfrs_r_total_reported"]).all()
    ref = st["KingClinicalStage"].str.replace("4A/B", "4B")
    assert (ref == st["kings_stage"]).mean() > 0.95
