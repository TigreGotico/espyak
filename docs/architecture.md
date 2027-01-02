# Architecture
<!-- agent-hint
covers: the pipeline from text to phonemes, the module map, the rules that decide fidelity to espeak-ng, and the test harnesses
source: espyak/api.py, espyak/clause.py, espyak/dictionary.py, espyak/render.py, test/parity_audit.py
generated: no
verify: for f in api constants data_paths phoneme_tab rule_compiler dictionary phoneme_program language_data voice numbers render clause clause_text phoneme_list __main__; do test -f espyak/$f.py || exit 1; done; test -f test/sweep.py && test -f test/corpus_sweep.py && test -f test/parity_audit.py
see: divergences.md
-->

This page gives the pipeline, the module map and the test harnesses of `espyak`. The package mirrors espeak-ng's grapheme-to-phoneme (G2P) front-end one module per espeak-ng
translation unit, so each piece of behavior maps directly back to the reference.

## Pipeline

```
text
 │  word split, charset decode
 ▼
translate word
 ├─ digits ─────────────► numbers.TranslateNumber   (ordinals, fractions, lakh/crore, …)
 └─ else
     ├─ dictionary _list exact-word lookup   (flags, multi-word ||, $text, $abbrev)
     ├─ prefix/suffix retranslation          (strip an ending → look up / re-translate the stem)
     ├─ TranslateRules → MatchRule           (groups1/2/3, pre/post context, $rules, endings)
     ├─ SetWordStress                        (STRESSPOSN_* + syllable weight + auto-secondary)
     └─ phonSWITCH? → re-translate in the switched language (foreign words)
 ▼
phoneme programs   (ChangePhoneme / InsertPhoneme, prevPh/nextPh predicates, AppendPhoneme)
 ▼
render → IPA / Kirshenbaum / stress / tie / separator
```

### Clause path

The languages of `CLAUSE_LANGUAGES` (`language_data.py`: `bg ca cs da de el en es eu fi fo fr hr hu it lt nl pl pt ro ru sk sv tr uk`, and their variants) go through the clause pipeline of espeak-ng:

```
text
 │  clause_text.read_clauses   (ReadClause)
 ▼
clause ── clause_text.split_words ──► one word buffer + word flags
 ▼
clause.ClauseTranslator        word by word, with the buffer around the word and the state of the clause
 │  $verbf/$nounf/$pastf, $atend/$atstart, multi-word entries, rules that read the next word
 ▼
one phoneme list for the clause
 ▼
phoneme_list.ClausePhonemes    regressive voicing, voice `replace`, phoneme programs, clause tonic
 ▼
IPA / Kirshenbaum / stress / tie / separator
```

A phoneme program can test the first phoneme of the next word there. French liaison depends on it: `z#`, `t#` or `n#` is spoken before a vowel and dropped before a consonant. `[[...]]` in the text holds phonemes, as in the `espeak-ng` program.

The other languages use the word-by-word pipeline above. To move a language to the clause path, add it to `CLAUSE_LANGUAGES` and compare a few hundred sentences with the oracle first: its `langopts` must be complete.

## Module map

| module | ports (espeak-ng) | responsibility |
| --- | --- | --- |
| `constants.py` | `translate.h` | every `RULE_*`/`FLAG_*`/`STRESSPOSN_*`/`NUM_*` constant - the byte-compatibility backbone |
| `data_paths.py` | - | locates the bundled `dictsource/`, `phsource/`, `lang/`; records the pinned oracle version |
| `phoneme_tab.py` | `synthdata.c` / `phoneme.h` | parse `phsource/phonemes` (+`ph_*` includes): Phoneme/PhonemeTable, inheritance, `ipa` strings, feature keywords |
| `rule_compiler.py` | `compiledict.c` | compile `*_rules`/`*_list` to in-memory rule groups with espeak's exact byte encoding (reversed pre-context, shared phoneme strings, two-letter buckets, `.Lnn` groups) |
| `dictionary.py` | `dictionary.c` | `LookupDict2`, `TranslateRules`, `MatchRule` (the scoring state machine), `SetWordStress`, endings, `GetVowelStress` |
| `phoneme_program.py` | `phonemelist.c` programs | `ChangePhoneme`/`InsertPhoneme`/`AppendPhoneme`, `prevPh`/`nextPh` conditions, place/voicing predicates |
| `language_data.py` | `tr_languages.c` + `lang/` voice files | per-language translator config: stress rule/flags, letter bits, conditions, number system |
| `clause_text.py` | `readclause.c`, `translate.c` tokeniser | split text into clauses, and a clause into the word buffer and the word flags |
| `clause.py` | `translate.c` `TranslateClause`, `translateword.c` | translate the words of a clause in their context and add them to one phoneme list |
| `phoneme_list.py` | `phonemelist.c`, `synthdata.c` `InterpretPhoneme`, `intonation.c` (stress only) | `MakePhonemeList`: voicing, replacements and phoneme programs over the whole clause |
| `voice.py` | `voices.c` `LoadVoice` | sub-dialect VARIANT loader - a `pt-br`/`en-us`/`es-419`/… voice file layers a phoneme table, `dictrules` conditionals and `replace`s over its shared base language |
| `numbers.py` | `numbers.c` | `TranslateNumber` + ordinals/fractions/romans, decimal-comma, lakh/crore, CJK myriads |
| `render.py` | `dictionary.c` output path | `WritePhMnemonic` + `GetTranslatedPhonemeString` → IPA / Kirshenbaum / stress / tie / separator |
| `api.py` / `__main__.py` | public surface | `G2P(lang).phonemize(...)` / `.render(...)` and the `espyak` CLI |

## The semantics that decide byte-compatibility

1. **`MatchRule` scoring and last-best-wins tie-break.** Per-rule points (~21/letter,
   20/letter-group, +35 two-letter-group bonus, ±score markers, distance penalties) with the
   `points >= best` comparison that lets later rules win ties.
2. **Compiled rule byte layout.** Pre-context stored reversed, shared phoneme strings after
   sorting, two-letter group bucketing, `.Lnn` letter groups stored longest-first.
3. **Byte-level pointer arithmetic.** The matcher steps over `bytes`, not `str`, so multi-byte
   UTF-8 and legacy-charset offsets line up with the C exactly.
4. **Dictionary flag bitfields** - overloaded/context-dependent bits, conditional flags vs
   `dict_condition`, skipword counts, `$text`/`$abbrev`/`$alt`.
5. **`SetWordStress`** - the `STRESSPOSN_*` algorithms, syllable weight, auto-secondary stress,
   and the clause / macron / `||`-multiword interactions.
6. **Phoneme programs** - context-dependent `ChangePhoneme`/`InsertPhoneme` (for example en `r` →
   `r/` before a non-vowel; the InsertPhoneme stress transfer behind spelled-acronym vowel
   reduction).
7. **`numbers.c` language branches** and the **`phonSWITCH`** mid-word language switch.

## Repository layout

```
espyak/            the engine, one module per espeak-ng translation unit (see the module map)
  data/            bundled espeak-ng dictsource/, phsource/ and lang/ (the tag is in data/VERSION)
docs/              this documentation; code-review/ holds the per-module reviews
examples/          runnable usage scripts
test/              unit tests, oracle fixtures, and the sweep, corpus and parity harnesses
```

## Verification harness

A pinned `espeak-ng 1.52.0` build is the reference ("oracle"). It generates the expected outputs in `test/` and the engine never calls it at runtime. The harnesses run in `force_compat` mode, which reproduces espeak-ng bugs on purpose:

```bash
pytest -q                                           # unit and fixture tests
python test/sweep.py 25                             # first 25 headwords of every *_list, vs the oracle
python test/corpus_sweep.py                         # real sentences across many languages
python test/parity_audit.py --cap 2000              # every headword of every language
python test/parity_audit.py --variants --cap 2000   # the same for the 22 sub-dialect variants
```

- `test/sweep.py N` compares the first `N` headwords of every `dictsource/*_list` with `espeak-ng -q --ipa` and writes `test/report.md`.
- `test/corpus_sweep.py` runs a hand-built corpus of real sentences.
- `test/parity_audit.py [--cap N]` tests every headword of every language, writes a per-language table and a JSONL file of every mismatch. `--variants` audits the dialect voices. [Remaining gaps](remaining-gaps.md) classifies the known mismatches.

Every dictionary `*_list` headword is a free test case. No result file of these runs is committed, so this documentation states no pass rate.

---
[← About](about.md) · [Home](index.md) · [Divergences →](divergences.md)
