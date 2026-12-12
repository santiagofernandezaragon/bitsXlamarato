"""Cap test no pot llegir dades reals, encara que siguin a datasets/ o data/raw/proact/."""
import pytest

from ela import config, proact


@pytest.fixture(scope="session", autouse=True)
def no_real_data(tmp_path_factory):
    empty = tmp_path_factory.mktemp("sense_dades")
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(config, "PROACT_RAW_FILES", empty)
        mp.setattr(proact, "PROACT_DIR", empty)
        yield
