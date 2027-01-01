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
    ("hu", "Hm...", "the oracle names the dots of an ellipsis"),
    ("en", "etc..com", "the oracle says one of two dots inside a word"),
    ("en", "….eu", "the oracle does not say a dot after an ellipsis"),
    ("it", "c.c. è", "the oracle reads the word after an abbreviation as a letter"),
    ("nl", "NÚ is het", "the stress of a word in capitals with an accent"),
    ("fr", "çgt", "the oracle says the cedilla of a spelled ç"),
    ("de", "am 12.,", "the dot of an ordinal at the end of a text"),
    ("pt", "©", "a replacement text that holds an English word"),
]


@pytest.mark.parametrize(
    "lang,text,why",
    [pytest.param(lang, text, why, marks=pytest.mark.xfail(
        strict=True, reason=f"{DOC}: {why}"))
     for lang, text, why in CASES],
)
def test_matches_oracle(oracle, lang, text, why):
    assert G2P(lang).phonemize(text) == oracle(text, lang)
