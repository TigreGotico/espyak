"""Inputs where espyak differs from the espeak-ng oracle.

Each case is a strict xfail: when a fix makes it match, the test turns red and the
marker must go. The mismatches are listed in TigreGotico/espyak#22.
"""
import pytest

from espyak.api import G2P

ISSUE = "TigreGotico/espyak#22"

CASES = [
    ("ca", "12345", "hundreds word starts with dɾ, oracle has tɾ"),
    ("ca", "3.14", "decimal point word puŋ is missing"),
    ("en", ".5%", "leading dot is not spoken"),
    ("en", "5.%", "oracle does not speak the percent sign after a trailing dot"),
    ("en", "a!=b", "the not part of != is missing"),
    ("en", "a>=b", "the greater part of >= is missing"),
    ("nl", "a|b", "pipe is read as one word that joins with b"),
]


@pytest.mark.parametrize(
    "lang,text,why",
    [pytest.param(lang, text, why, marks=pytest.mark.xfail(
        strict=True, reason=f"{ISSUE}: {why}"))
     for lang, text, why in CASES],
)
def test_matches_oracle(oracle, lang, text, why):
    assert G2P(lang).phonemize(text) == oracle(text, lang)
