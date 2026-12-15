"""The copy of petropandas.ima, and the report on stored names."""

import hashlib
from pathlib import Path

import pytest
from conftest import create

ROOT = Path(__file__).parents[1]
COPY = ROOT / "src" / "petroapi" / "ima"
SOURCE = ROOT.parent / "petropandas" / "src" / "petropandas" / "ima"


def _files(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.suffix in (".py", ".csv"))


def test_copy_is_unedited():
    sums = dict(
        line.split()[::-1] for line in (COPY / "SHA256SUMS").read_text().splitlines()
    )
    assert sorted(sums) == _files(COPY)
    for name, digest in sums.items():
        assert hashlib.sha256((COPY / name).read_bytes()).hexdigest() == digest, name


@pytest.mark.skipif(not SOURCE.is_dir(), reason="no petropandas checkout")
def test_copy_is_current():
    assert _files(COPY) == _files(SOURCE), "run scripts/sync_ima.py"
    for name in _files(SOURCE):
        assert (COPY / name).read_bytes() == (SOURCE / name).read_bytes(), name


def test_mineral_report(alice, ids, capsys):
    base = f"{ids['project_id']}/{ids['sample_id']}"
    url = f"/api/v2/analyses/{base}?allow_custom_mineral=true"
    body = {"kind": "spot", "label": "s", "mineral": "stuff", "values": {}}
    create(alice, url, [body])
    from petroapi import mineral_report

    mineral_report.main()
    out = capsys.readouterr().out
    assert "'Grt' (2) -> Grt = Garnet\n" in out
    assert "'stuff' (1) -> 'stuff', not a known mineral, kept" in out
    assert mineral_report.describe("gt") == "Grt = Garnet (changed)"
