"""The top section of README.md is shared word for word with the sibling repo.

The block between <!-- shared:start --> and <!-- shared:end --> must be identical
in tx-county-watch and fl-county-watch. This test compares the two when the
sibling is checked out next to this repo, and skips otherwise (as on CI).
"""
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
SIBLINGS = ("tx-county-watch", "fl-county-watch")
START, END = "<!-- shared:start -->", "<!-- shared:end -->"


def shared_block(readme: Path) -> str:
    text = readme.read_text(encoding="utf-8")
    assert text.count(START) == 1 and text.count(END) == 1, f"{readme}: markers missing or repeated"
    return text.split(START, 1)[1].split(END, 1)[0]


def test_shared_block_present():
    assert shared_block(HERE / "README.md").strip()


def test_shared_block_matches_sibling():
    others = [HERE.parent / name / "README.md" for name in SIBLINGS if name != HERE.name]
    others = [p for p in others if p.exists()]
    if not others:
        pytest.skip("sibling repo not checked out next to this one")
    mine = shared_block(HERE / "README.md")
    for other in others:
        assert shared_block(other) == mine, (
            f"README shared section differs from {other}; edit both copies to match"
        )
