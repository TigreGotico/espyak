# Justified divergences from espeak-ng
<!-- agent-hint
covers: the cases where the default espyak engine deviates from espeak-ng, each with its linguistic basis and source
source: espyak/dictionary.py, espyak/api.py, test/test_known_mismatches.py
generated: no
verify: test -f test/test_known_mismatches.py && grep -q 'force_compat' espyak/api.py && for id in shn-tone-marks nl-ige-suffix-recursion pt-remove-accent-final-s; do grep -q "$id" docs/divergences.md || exit 1; done
see: remaining-gaps.md
-->

`espyak` aims to reproduce espeak-ng's grapheme-to-phoneme output. The default engine may
deviate from espeak-ng only when espeak-ng is linguistically wrong: its output must
contradict the documented phonology or orthography of the language. A purely code-internal
inconsistency ("espeak contradicts its own data") is not sufficient. The divergence must
correct a genuine linguistic error, and must cite an authoritative external source (the
Unicode Standard, a reference grammar or phonology, or a recognized standards body) for that
linguistic claim.

Two modes:

- **`G2P(lang)` (default, `force_compat=False`)** - the linguistically correct G2P. It may
  deviate from espeak-ng exactly at the entries below.
- **`G2P(lang, force_compat=True)`** - the mode that copies espeak-ng, bugs included. Some outputs still differ, see [Remaining gaps](remaining-gaps.md). The parity
  audit (`test/parity_audit.py`) runs in this mode, so "parity %" measures bug-exact
  fidelity.

Every deviation must: (1) be gated on `force_compat` so the bug-exact path still matches
espeak, (2) rest on a linguistic basis (espeak's output is wrong about the language), (3)
cite an authoritative external source for that linguistic claim, (4) name the espeak
mechanism that is wrong, (5) show the evidence, (6) be listed here.

---

## `shn-tone-marks` - Shan tone marks mis-classified as separators by espeak

**Languages:** `shn` (Shan)

**Input → output:**

| input | default (`espyak`, correct) | `force_compat` / espeak-ng |
|-------|------------------------------|----------------------------|
| ၵႃ   (no mark) | `kˈa1` | `kˈa1` |
| ၵေး  (mark း)  | `kˈa1e4` | `kˈa1e4` |
| ၵေႇ  (mark ႇ)  | `kˈa1e2` | `k` (vowel dropped) |
| ၵႃႇ  (mark ႇ)  | `kˈa2` | `kˈa1` |

**Who is correct:** espyak (default). The Shan tone marks carry phonemic tone.

**Linguistic basis (authoritative sources):**

- The Unicode Standard names these four characters as tone marks, not punctuation:
  U+1087 `MYANMAR SIGN SHAN TONE-2`, U+1088 `MYANMAR SIGN SHAN TONE-3`,
  U+1089 `MYANMAR SIGN SHAN TONE-5`, U+108A `MYANMAR SIGN SHAN TONE-6` - Myanmar block
  (U+1000-U+109F), <https://www.unicode.org/charts/PDF/U1000.pdf> (per-character refs e.g.
  <https://www.compart.com/en/unicode/U+1087>). Treating them as clause separators directly
  contradicts their normative Unicode identity as spacing combining tone marks.
- Shan is a tonal language with five phonemic tones (a sixth used for emphasis or in the
  north); syllable tone is contrastive, so minimal pairs differ by tone alone. Wikipedia, *Shan language*
  <https://en.wikipedia.org/wiki/Shan_language>; Omniglot, *Shan* <https://www.omniglot.com/writing/shan.htm>;
  R. Ishida (W3C i18n), *Shan orthography notes* <https://r12a.github.io/scripts/mymr/shn.html>.

Dropping a tone mark loses phonemic information (it produces a different word), so
reproducing espeak's drop is justified only under `force_compat` (bug-exact mode), never by
default.

**Why espeak is wrong (evidence):** espeak mis-classifies four of the five tone marks -
ႇ/ႈ/ႉ/ႊ (U+1087-108A) - as clause separators, not syllable marks. `espeak-ng -X` on ၵေႇ
splits it into two clauses (`Translate 'ၵေ'` then `Translate 'ႇ'`). The bare `ၵေ` renders as
just `k` because the ေ vowel needs a following element, and the mark renders nothing, so
ၵေႇ → `k`. Only း (U+1038) survives as a real syllable mark (ၵေး → `kˈa1e4`, kept from its
dict entry).

**Implementation:** `LANGS["shn"]` is a tone language (`tone_language: 1`); the default engine
keeps the marks and applies their tones. The bug is reproduced only under `force_compat` via
`compat_separators: "ႇႈႉႊ"`, which turns those four chars into word separators before
tokenization, so the syllable splits and the bare vowel drops.

**Long-vowel tone rendering (replicated):** espeak's `--ipa` renders the tone after a vowel
that has an explicit `ipa` string as a copy of that vowel - ၵႄ → `kˈɛɛ`, ၵၢ → `kaːaː`,
ၵႆ → `kˈəiəi` - while short/mnemonic vowels (no ipa: a/i/u) keep the tone digit (ၵႃ → `kˈa1`).
`force_compat` reproduces this via `compat_long_vowel_tone` (`_shn_long_vowel_tone_copy`); the
default engine keeps the correct tone digit.

**Orphaned-mark codepoint spelling (partly replicated):** when the asat ် (U+103A) splits off
as its own token, it can orphan a following mark; espeak's TranslateLetter then spells that
mark by its codepoint - `(en)<Myanmar alphabet name>(shn)<"letter"><hex-digit names>`, for
example ၵၵ်း → `kk (en)mjˈɑː1nmɑːɑː(shn)lˈe1təənˈɛɛŋsˈo1nsˈaːaːmpˈɛɛt` ("Myanmar letter
1038"). For the visarga း (U+1038), this verbalization is a constant string (the same for
every word), so `force_compat` reproduces it via `compat_spell_orphan_visarga`. Cases where a
medial (for example ွ U+103D) is the orphaned codepoint are not replicated: their hex run is
position-dependent, and espeak's segmentation of the medial diverges from espyak's (it
renders the medial in the consonant cluster), so both the prefix and the suffix differ. A
faithful fix would need espeak's full Myanmar segmentation plus phoneme-level
language-switching, since the (en) Myanmar name carries the shn tone-copy on English
consonants. Those remain `force_compat` mismatches.

---

## `nl-ige-suffix-recursion` - espeak drops the stem body of `nadelige` / `nalatige`

**Languages:** `nl` (Dutch)

**Input → output:**

| input | default (`espyak`, correct) | `force_compat` / espeak-ng |
|-------|------------------------------|----------------------------|
| nadelige | `naːdˈeːləɣə` | `naːˈə` (stem body dropped) |
| nalatige | `naːlˈaːtəɣə` | `naːˈə` (stem body dropped) |
| nadelig  | `naːdˈeːləx` | `naːdˈeːləx` |
| matige   | `mˈaːtəɣə` | `mˈaːtəɣə` |
| zodanige | `zoːdˈaːnəɣə` | `zoːdˈaːnəɣə` |

**Who is correct:** espyak (default). *nadelige* and *nalatige* are the inflected
(attributive) forms of the adjectives *nadelig* ("disadvantageous") and *nalatig*
("negligent"): the stem is pronounced in full, and the inflectional *-e* adds a final schwa,
/naːˈdeːləɣə/ and /naːˈlaːtəɣə/. Collapsing the word to /naːˈə/ deletes the entire stem body
(*d eː l* / *l aː t*), producing a non-word.

**Linguistic basis (authoritative sources):**

- Dutch attributive adjective inflection adds a schwa *-e* to the base form; the base is
  pronounced unchanged and *-e* is realized as /ə/. G. Booij, *The Phonology of Dutch*
  (Oxford, 1995), ch. on adjectival inflection; Wikipedia, *Dutch grammar - Adjectives*
  <https://en.wikipedia.org/wiki/Dutch_grammar#Adjectives>.
- Intervocalic *-g-* in *-ige* is the voiced velar fricative /ɣ/. Wikipedia, *Dutch phonology*
  <https://en.wikipedia.org/wiki/Dutch_phonology>.

Deleting the stem body loses all of its phonemes and produces a different, unpronounceable
word, so reproducing espeak's collapse is justified only under `force_compat`, never by
default.

**Why espeak is wrong (mechanism and evidence):** the ending `@) ige (_S1m` is a SUFX_M
("multiple suffixes") rule. On removing it, espeak re-translates the stem with
want-endings so a further suffix can be stripped (translateword.c:496-505), and that
re-translation runs the rules with `FLAG_SUFFIX_REMOVED`. Under that flag, a word-initial
prefix rule can win the match: the stems `nadelig`/`nalatig` open with the removable `na`
prefix (`_) na (C@@P2 → nˈaː`), which matches as a two-letter `SUFX_P` ending, and
`TranslateRules` returns empty body phonemes with `nˈaː` carried in `end_phonemes` and
`SUFX_P` set. Because `SUFX_P` is set, espeak's loop performs no further `RemoveEnding` and
never re-appends the stem body, so `AppendPhonemes` yields only that `na`-prefix fragment
plus the outer suffix schwa: `nˈaː` + `ə` → `naːˈə`. `espeak-ng -q -X -v nl nadelige` shows
the stem re-translation stopping after `_) na (` (`Translate 'nadelig'` → `na:'@`). Stems that
do not open with a prefix rule (*matige*, *gunstige*, *zodanige*) re-translate in full and
stay untouched, so the collapse is not word-specific: it emerges from the prefix/suffix
interaction.

**Implementation:** `_translate_with_suffix` (api.py). Under `force_compat` only, when the
ending is `SUFX_M`, the stem is re-translated with `want_endings=True`. If that returns an
empty body with `SUFX_P` set (the `na`-prefix-as-ending case), the stem body is dropped and
the word collapses to the returned prefix fragment plus the outer suffix phonemes. The
default engine skips this branch and re-translates the full stem.

---

## `pt-remove-accent-final-s` - espeak strips `-s` after a non-native accented vowel

**Languages:** `pt` (and any `remove_accent` language with the same trigger)

**Input → output:**

| input | default (`espyak`, correct) | `force_compat` / espeak-ng |
|-------|------------------------------|----------------------------|
| pròs | `pɹˈʊʃ` | `pɹˈuʃ` |
| tòs  | `tˈʊʃ` | `tˈoʃ` |
| pros | `pɹˈʊʃ` | `pɹˈʊʃ` |
| após | `ɐpˈɔʃ` | `ɐpˈɔʃ` |

**Who is correct:** espyak (default). `pròs` is not a Portuguese word, and the grave accent
is non-native. espyak's default treats `ò` as plain `o`, so the `o (s_ → =U` context rule
fires and yields the lax `ʊ` of plain `pros`, which is the linguistically defensible reading.

**The espeak bug (`force_compat` reproduces it):** `ò` (UTF-8 `0xC3 0xB2`) matches no `pt`
rule group, so espeak hits the `remove_accent` restart (dictionary.c:2229), which does an
in-place single-byte replace `p[-1]=ix` over the 2-byte char. The resulting malformed buffer
lets the `A) s (_S1` `RULE_ENDING` (`et=0xff800001`) survive: espeak strips the final `-s`,
re-translates the accented stem in isolation (`prò → pɹˈu`), and re-appends `s#` → `pɹˈuʃ`.
Plain `pros` produces the same `RULE_ENDING` while matching, but the winning `s`-rule
discards it (`end_type=0`), so no strip happens. This fires only for a non-native accented
vowel immediately before a lone word-final `s`; native-accent words (após, três, país, avós)
and plain `-s` words (livros, casas) are unaffected in both modes.

---
[← Architecture](architecture.md) · [Home](../README.md) · [Remaining gaps →](remaining-gaps.md)

---

## `native-digits` - espeak drops the decimal digits of other scripts

**Languages:** every language of the clause path (`CLAUSE_LANGUAGES`)

**Input → output (`en`):**

| input | default (`espyak`, correct) | `force_compat` / espeak-ng |
|-------|------------------------------|----------------------------|
| `٥` (Arabic-Indic) | `fˈaɪv` | nothing |
| `５` (full width) | `fˈaɪv` | nothing |
| `१२` (Devanagari) | `twˈɛlv` | nothing |
| `1२` | `twˈɛlv` | `wˈɒn` |

**Who is correct:** espyak (default). These characters are digits, and a number that is not spoken is
lost information.

**Linguistic basis (authoritative source):** the Unicode Standard gives these characters the general
category Nd (decimal number) and the numeric values 0 to 9 (chapter 4, section 4.6 *Numeric Value*,
<https://www.unicode.org/versions/latest/>), so `१२` is the number 12.

**Why espeak is wrong (evidence):** `NonAsciiNumber` (translateword.c) turns the digits of Arabic and
Indic scripts into ASCII digits, so espeak means to speak them, but it is only called when a word is
spelled. The number code tests `IsDigit09`, and the rules skip a character they do not know, so
`espeak-ng -v en "٥"` prints an empty line.

**Implementation:** `_ascii_digits` (`espyak/clause.py`) writes the digits as 0-9 before the clause is
read. `[[phoneme input]]` is not changed. `force_compat` leaves the text as it is.

---
[← Architecture](architecture.md) · [Home](index.md) · [Remaining gaps →](remaining-gaps.md)
