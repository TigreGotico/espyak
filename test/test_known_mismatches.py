"""Inputs where espyak differs from the espeak-ng oracle.

Each case is a strict xfail: when a fix makes it match, the test turns red and the
marker must go. The mismatches are listed in docs/remaining-gaps.md.
"""
import pytest

from espyak.api import G2P

DOC = "docs/remaining-gaps.md"

CASES = [
    ("es", "5º", "the ordinal 'quinto' keeps its own stress"),
    ("fr", "21er", "an irregular ending on a compound number"),
    ("hu", "3-as", "the short form of a number before a suffix"),
    ("lt", "47", "t and the next s are read as one phoneme"),
    ("el", "στ' αυτό", "the oracle spells στ'"),
    ("es", "a×b", "the oracle loses the name it takes from English"),
    ("hu", "Hm...", "the oracle names the dots of an ellipsis"),
]


@pytest.mark.parametrize(
    "lang,text,why",
    [pytest.param(lang, text, why, marks=pytest.mark.xfail(
        strict=True, reason=f"{DOC}: {why}"))
     for lang, text, why in CASES],
)
def test_matches_oracle(oracle, lang, text, why):
    assert G2P(lang).phonemize(text) == oracle(text, lang)
