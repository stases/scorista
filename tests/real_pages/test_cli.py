import sys

import pytest
import real_pages


@pytest.fixture
def no_pipeline(monkeypatch):
    """Any attempt to start processing fails: the pipeline module cannot be imported."""
    monkeypatch.setitem(sys.modules, "pipeline", None)


@pytest.mark.parametrize(
    "argv",
    [
        ["--works", "IMSLP17231"],
        ["--works", "IMSLP28078", "IMSLP04771"],
        ["--works", "IMSLP28078", "--sealed-run"],
        ["--works", "IMSLP17231", "--sealed-run", "--look", "pictures"],
        ["--works", "IMSLP00000"],
    ],
)
def test_refused_before_any_work(argv, tmp_path, capsys, no_pipeline):
    sealed = tmp_path / "imslp_scans" / "sealed_test"
    sealed.mkdir(parents=True)
    before = sorted(tmp_path.rglob("*"))
    assert real_pages.main([*argv, "--data", str(tmp_path)]) == 2
    assert "refused" in capsys.readouterr().err
    assert sorted(tmp_path.rglob("*")) == before


def test_allowed_works_reach_the_pipeline(tmp_path, no_pipeline):
    with pytest.raises(ImportError):
        real_pages.main(["--works", "IMSLP28078", "--data", str(tmp_path)])
