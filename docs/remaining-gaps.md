# Remaining gaps in `force_compat` parity
<!-- agent-hint
covers: the known differences between espyak in force_compat mode and espeak-ng, grouped by cause
source: test/parity_audit.py, espyak/dictionary.py, espyak/api.py
generated: no
verify: test -f test/parity_audit.py && grep -q 'force_compat' espyak/api.py && grep -q 'LookupDictList' docs/remaining-gaps.md
see: ../README.md
-->

This page lists the known differences between `espyak` in `force_compat` mode and espeak-ng 1.52.0, grouped by cause, with the espeak-ng engine bugs that `force_compat` reproduces on purpose.

`force_compat` mode aims to reproduce espeak-ng byte for byte, bugs included, and `test/parity_audit.py` measures the headword agreement. `python test/parity_audit.py --cap 2000` compares every headword of every language that has a `_list` with the espeak-ng binary and prints the per-language table. No result file of that run is committed, so this page states no agreement figure. Each group below was traced to a deterministic mechanism of espeak-ng, not to formant synthesis.

## Engine bugs that `force_compat` reproduces

The last four are genuine espeak engine bugs, reproduced under `force_compat` (the default
engine keeps the linguistically correct reading), each gated on its exact trigger and
documented in `docs/divergences.md`:

| lang | input | oracle (`force_compat`) | default (correct) | espeak bug reproduced |
|------|-------|--------|--------|----------------|
| pt | `pròs` | `pɹˈuʃ` | `pɹˈʊʃ` | malformed-multibyte `remove_accent` buffer strips `-s` (dictionary.c:2229); default = plain `pros` |
| nl | `nadelige` | `naːˈə` | `naːdˈeːləɣə` | `SUFX_M`/`SUFX_Q` stem-truncation via the `na` prefix; default = full word |
| nl | `nalatige` | `naːˈə` | `naːlˈaːtəɣə` | same as `nadelige` |
| ar | `ع` | `ˈʕʕˈaːjn` | `ˈʕʕˈaːjn` | gemination + tonic on a *stressed* syllabic consonant (unstressed `s̪-ˈuːrah` unchanged) |

Each was verified with an instrumented espeak-ng build and a full-audit strict-subset check
(the target word removed, zero added). For pt and nl, the default engine is deliberately more
linguistically correct than espeak; only `force_compat` reproduces the bug, so the parity
audit stays byte-exact.

## Clause path and word path

The languages of `CLAUSE_LANGUAGES` (`espyak/language_data.py`) translate a whole clause to one phoneme list, as espeak-ng does ([Architecture](architecture.md#clause-path)). For them the gaps below that wait for the "clause-level phoneme-list rework" no longer apply: the `ru` `replace 03 a a#` order, the clause-level regressive voicing, the spelled letters and abbreviations, and the words that depend on the words around them. The rest of this page describes the word path of the other languages.

What still differs on the clause path:

| lang | input | espeak-ng | espyak | cause |
|------|-------|-----------|--------|-------|
| es | `5º` | `kintˈo` | `kˈinto` | the stress of one ordinal |
| fr | `21er` | `pʁəmjˈe` | `vɛ̃teˈœ̃ ˈe` | an irregular ending on a compound number |
| hu | `3-as` | `hˈaːrmˌɑʃ` | `hˈaːromˌɑʃ` | the `e` variant of a number before a suffix (`hu_number_e`) is not ported |
| lt | `47` | `…ɕimtʂeptʲiːnʲˈɪ` | `…ɕimtsʲeptʲiːnʲˈɪ` | `t` and the next `s;` are read as one phoneme |
| el | `στ' αυτό` | `sˌiɣmatˈaf aftˈo` | `st aftˈo` | espeak-ng spells `στ'` |
| hu, uk | `Hm...` | `hˈaːˌɛmmpontpontpont` | `hˈaːˌɛmm` | espeak-ng names the dots of an ellipsis |
| es, it, ca | `a×b` | `a βˈe` | `a (en)tˈaɪmz(es) bˈe` | espeak-ng loses the replacement text of a symbol it takes from English |
| fr | `ա` | `(en)ɑːmˈiːniən(fr)ˈaː` | `(en)ɑːmˈiːniən(hy)ˈaː(fr)` | two switches of language next to each other: espeak-ng reads the letter with the phonemes of the voice |
| de | `aneinander` | `ˌan1aɪnˈandɜ` | `ˌanaɪnˈandɜ` | a typing error in `de_list` (`an1aIn`); espyak leaves the `1` out |

`test/test_known_mismatches.py` holds the main cases.

---

### (A) Phoneme-level language switch

**The faithfulness gap.** espeak's `TranslateWord2` emits an in-band `phonSWITCH`
phoneme and calls `SetTranslator2`, re-translating a foreign or unknown run in place on
the shared `ph_list2` buffer. The source language's post-processing (stress copy, tone
copy, regressive voicing) then runs over the switched phonemes. espyak switches at the
string level instead: it re-renders the foreign run with a cached `G2P(lang)` and brackets
the result `(lang)…(orig)` (see `docs/code-review/api-rule_compiler.md` D8). The output
surface matches when the switch is clean, and diverges when the source language's
post-processing must cross the boundary, or when the switched run produces nothing in
espyak.

The shn codepoint-spelling sub-case of this is handled: an in-band `\x01<hex>\x02` sentinel carries the codepoint spelling and the
phonSWITCH so shn's tone post-pass crosses it (`d921a45`).

**What remains:**

| lang | input | espeak (oracle) | espyak (got) |
|------|-------|-----------------|--------------|
| nog | `книга` | `(ru)knʲˈiɡa(nog)` | `` (empty) |

**Affected:** `nog` (whole Russian words switch to `ru`, and espyak's `nog` rules cannot
translate them and emit empty). Closing this needs the
phoneme-level switch (a shared buffer the source post-processor runs over) rather than the
string-level bracket.

---

### (B) Letter-name / abbreviation / symbol spelling

`LookupDictList` (`dictionary.md` §7) handles dotted abbreviations (`a.b.c`), SUFX-stripped
re-lookup, the `FLAG_ACCENT` fallback chain, and the spelled-letter expansion chain. Its
long tail is the biggest systematic bucket. It surfaces as a single letter, a two-letter
abbreviation, a dotted form, or a symbol whose name espeak expands and espyak does not (or
expands differently):

| lang | input | oracle | got |
|------|-------|--------|-----|
| ar | `ع` | `ˈʕʕˈaːjn` (letter name) | `ʕ-ˈaːjn` |
| gd | `w` | `dˈɔhbəljuː` | `dˈɔbəljuː` |

**Affected (spread thin):** `ar`, `gd`, `ml`, `kok`, `bpy` and many one-fail languages. Each is its
own micro-fix.

**`ko` `$text` respellings that carry a `/` variant marker (3 entries).** `ko_list` gives
three sandhi respellings as two `/`-separated alternatives: `곗날→곈ː날/겐ː날`,
`툇마루→퇸ː마루/퉨ː마루`, `가ᅬᆺᅵᆯ→가ᅬᆫ닐/가ᅰᆫ닐`. espeak re-injects the `$text` value as a single
word (translate.c FLAG_TEXTMODE), and the embedded `/` makes that word unpronounceable, so it
falls into `SpeakIndividualLetters` (translateword.c:749) → `TranslateLetter` per character.
There, `TranslateChar` (translate.c:850) decomposes each syllable into jamo with the `*insert`
recursion, and the ko dict-list letter-name entries (`ᄀ gij'@q`, `ᄂ ni;'u-n`) fire for the
isolated initials while the rules voice the medials/finals, dropping the length mark and the
whole post-`/` variant: `곗날 → ɡijˈʌq jˈe t- niˈɯn ˈɐ ɫ`. espyak already reproduces the
per-jamo pieces exactly (standalone `ᄀ→ɡijˈʌq`, `ᅨ→jˈe`, `ᆫ→n`, `ᄂ→niˈɯn`, `ᅡ→ˈɐ`, `ᆯ→ɫ`), but
the word-context token (`t-`, where the isolated final ㄴ gives `n`) is an emergent artifact
of the exact `SpeakIndividualLetters`/`*insert`/`SetSpellingStress` buffer path over the
`/`-carrying decomposed string, not any clean per-jamo mapping. A faithful port is
disproportionate to three dictionary entries, so espyak instead renders both `/`-variants as
syllables and joins them.

---

### (C) Word stress / vowel quality / voicing

Per-word differences appear where espeak emits an open/close vowel, a length, a voicing, or
a stress placement that is lexically or context-conditioned and not derivable from the
bundled rule data, or is non-reproducible. This bucket holds the entire irreducible floor
plus the rule-recoverable stress residue.

| lang | input | oracle | got | class |
|------|-------|--------|-----|-------|
| la | `pro` | `pˈrɔ` | `prˈɔ` | onset-cluster stress: nonsyllabic `@-` as a pitch syllable (see floor #3) |
| pt | `pròs` | `pɹˈuʃ` | `pɹˈʊʃ` | grave-accent vowel path short-circuits `o (s_ → =U` (see floor #1) |
| ko | `곗날` | jamo-by-jamo letter names | syllable render | `/`-variant `$text` respell buffer path |

Closed entries of this bucket: `ru радио`, `tr ben`, `sr/hr/bs
uxd`/`sl`, `cs byl`, `ky эмнеге`, `is vegna`, `af cliché`, `cmn 都`, `it й` were each fixed by
porting the responsible mechanism (`phonSYLLABIC` counting, `ImportPhoneme` voicingswitch
reset, letter-group overrides, `CountVowelPosition` semantics, raw dict keys,
`SetLetterVowel`, and the `StressCondition` consonant/`LOPT_REDUCE=2` arms).

---

### (D) `numbers.c` branches

`numbers-config.md` §2 lists roman, myriads/lakh, feminine/`M_Variant`, `DFRACTION`,
`NUM_VIGESIMAL`, the Devanagari-numeral path, and ordinal sub-machinery as unported:

| lang | input | oracle | got |
|------|-------|--------|-----|
| mr | `२४` | `tʃoːvˈiːs` (24 spoken) | `tʃˈaːɾ` (Devanagari-numeral path) |
| py | `6` | `ˈə` | `hlˈis` (digit-name path) |

**Affected:** `py`, `mr`, plus assorted digit-bearing inputs. Each is a bounded port of a known
`numbers.c` branch.

---

## The clause-tonic-ordering floor

Inside bucket C (and a slice of A) sit cases whose mechanism is fully deterministic, not
formant synthesis (an earlier "synthesis-allophone" verdict on these entries was wrong, the
same error made and corrected for `sr/hr/bs uxd`), but whose byte-exact port is blocked
because espyak applies the clause-intonation tonic before the phoneme programs (via
`set_word_stress(tonic=4)` at the nucleus re-render), where espeak applies it after
(`CalcPitches`, post-`InterpretPhoneme`). Reproducing them needs the per-word render reworked
into espeak's clause-level phoneme-list model, the same architectural change floor #3 needs.
The clause path has this model, so item 2 and item 7 only concern the languages that are not on it.

1. **`pt pròs` - espeak multibyte `remove_accent` buffer bug (`pɹˈuʃ` vs `pɹˈʊʃ`).** This is
   not synthesis. An instrumented C trace shows `ò` (UTF-8 `0xC3 0xB2`) matches no pt rule
   group (`points==0`, pt has no 0xC3 group nor an `ò` group2 entry), so espeak hits the
   `remove_accent` restart (dictionary.c:2229). That restart does an in-place byte
   replacement `p[-1]=ix` on a 2-byte char, leaving the buffer malformed such that the `A) s
   (_S1` rule's `RULE_ENDING` (`et=0xff800001`) is kept: espeak strips the final `-s`,
   re-translates the isolated stem `prò`→`pɹˈu`, and appends `s#`. Plain `pros` produces the
   same `RULE_ENDING` while matching, but the winning `s`-rule discards it (`end_type=0`), so
   no strip happens. espyak's clean-UTF-8 `remove_accent` rebuilds `pros` and re-translates
   it whole → `o (s_ → =U` → lax `ʊ` (which is what plain `pros` gives, arguably more
   correct). Reproducing the espeak output means replicating a malformed-multibyte-buffer
   artifact that would affect any Latin word with a non-native accented vowel plus a final
   `s` across all remove_accent languages, so it is deferred with C-evidence (one
   nonsense-word headword, engine-wide risk to reproduce an espeak bug).
2. **`ru` `a`/`ɑ` (`могла`/`смогла`/`побыла`).** This is not a synthesis allophone. The
   mechanism is the voice file `lang/zle/ru` directive `replace 03 a a#`: in
   `SubstitutePhonemes` (phonemelist.c:85-104), a word-final `a` in a non-primary syllable
   (flag `0x2`: `(stresslevel & 0x7) > 3` skips stressed ones) is replaced by phoneme `a#`,
   which renders IPA `a` and, unlike phoneme `a`, has no `thisPh(isMaxStress) →
   ChangePhoneme(A)` branch, so it never becomes `A`/`ɑ`. For `$u2` `могла`, espeak's
   `SetWordStress(tonic=-1)` leaves the final vowel secondary (`unstressed_wd2`=3), the
   replace fires (3 ≯ 3) → `a#`, and only the later `CalcPitches` promotes the stress mark
   to primary `ˈ`, after the programs, so `a#` is locked. espyak's clause-nucleus re-renders
   the isolated word with `set_word_stress(tonic=4)`, promoting the final vowel to primary
   (4) before the programs; the replace's `>3` guard then skips it and the `a` program fires
   `ChangePhoneme(A)` → `ɑ`. This was verified with an instrumented espeak-ng 1.52
   (`StressCondition`/`InterpretPhoneme`/`SubstitutePhonemes` prints): the oracle
   `ph_list2` carries phoneme `a`, sl=3, and it is `SubstitutePhonemes` that swaps it to
   `a#`. espyak already parses this directive (`VoiceConfig.replaces`) but never applies it.
   The path is reachable, but a byte-exact fix for the isolated (nucleus) case is blocked by
   the clause-tonic ordering above.
3. **Two-level stress: nonsyllabic vowels as pitch syllables** (`la pro`/`prae`/`trans`
   → `pˈrɔ` not `prˈɔ`; `ar ع` → `ˈʕʕˈaːjn`; and the clause-level `de ich habe es`,
   `fr je le` nucleus relocation). espeak runs `SetWordStress` (which excludes a nonsyllabic
   `@-` from the stress count, dictionary.c GetVowelStress `!phNONSYLLABIC`) and then a
   separate intonation pass (`count_pitch_vowels`, intonation.c) that counts every `phVOWEL`,
   including nonsyllabic `@-`, as a pitch syllable (`SFLAG_SYLLABLE`, translate.c:618) and
   places the clause tonic there. So the tonic can land on a reduced onset schwa that carries
   no stress and renders as a bare `ˈ` before the following consonant (`p'@-*O` → `pˈrɔ`).
   espyak's nucleus works on the rendered IPA marks of a per-word render, which has already
   collapsed the `@-`. Reproducing this needs the per-word render reworked into espeak's
   clause-level phoneme-list model, exposing pre-intonation per-syllable stress levels, an
   engine-wide architectural change disproportionate to the handful of affected words.
4. **`ro reacţiona` prefix-stress** (`rˌeaktsjˈona` vs `rˌeaktsjonˈa`): the shared de/nl/af
   `confirm_prefix` branch places the primary one syllable earlier than espyak's stem
   re-translation does. Reproducing it needs espeak's exact prefix-confirm loop.
5. **`nl` `nadelige`/`nalatige` oracle `$2`-collapse** (`naːˈə`): a genuine espeak bug,
   confirmed by instrumenting the oracle. The `$2` word matches the `@) ige [@]` suffix rule
   and then espeak removes the final `-e` and recursively re-translates the stem
   (`Translate 'nadelig'` / `Translate 'nalatig'`). Standalone `nadelig` → `naːdˈeːləx`
   (full, correct), but the recursive re-translation inside `nadelige` truncates the stem:
   the oracle's `ph_list2` is only `n aː ə` (`d eː l` dropped) → `naːˈə`. This is an oracle
   self-inconsistency: espyak's default engine emits the correct full `naːdˈeːləɣə`.
   Reproducing the truncation would require porting espeak's buggy
   `RemoveEnding`/suffix-recursion control flow and gating it to `force_compat`, so it is
   deferred as narrow, with a high risk of truncating other nl `-ige` words.
6. **Base-engine deleted-phoneme / segmentation cases** (for example `is gegnum` `hn#`
   mnemonic leak, `ko` Hangul jamo spelling): espeak's segmentation deletes or reorders
   phonemes via synthesis-time state that espyak's render does not model.
7. **Clause-level regressive voicing runs after the phoneme programs, not before.**
   espeak calls `SetRegressiveVoicing` on the whole clause list (phonemelist.c:214-216)
   before `InterpretPhoneme` executes the phoneme programs. espyak renders word by word, so
   the clause pass (`_apply_cross_word_voicing`) necessarily runs on lists whose programs
   have already fired, and it only rewrites a phoneme where appending the next word changes
   the result. Where a program has already substituted the word-final phoneme, the later
   voicing pass sees a different phoneme from the one espeak saw: `pl gnieść wgrał` → oracle
   `ɡɲʲˈɛʑdʑ vɡrˈaw`, espyak `ɡɲʲˈɛɕtɕ vɡrˈaw` (the word-final `Z;`/`dz;` have already been
   rendered voiceless by their own programs, so the cross-word `v` finds nothing to switch).
   Fixing this needs the per-word render reworked into espeak's clause-level phoneme-list
   model, the same architectural change item 3 above is blocked on.

These put a floor under byte-for-byte agreement.

---

## Sub-dialect VARIANT system (voices)

`espyak/voice.py` ports espeak's voice/variant mechanism (`LoadVoice`, `voices.c`): a
sub-dialect (`pt-br`, `en-us`, `es-419`, `ca-va`, …) is a small voice/lang file under
`espyak/data/lang/<family>/<code>` that layers over a shared base language. The base
translator config comes from the voice's first `language` line (`strtok`'d on `-`: `pt-br`
→ `pt`, `en-us` → `en`); the rules/dict/_list base name is that same value unless a
`dictionary <name>` keyword overrides it (`nb`: `language nb` + `dictionary no` → dict
`no`). The variant then layers the phoneme table (`phonemes <t>`), the dict conditionals
(`dictrules N` → `dict_condition` bits selecting `?N` entries in the shared dict), and
post-translation phoneme `replace`s (`replace <flags> <old> <new>`, applied on the final
phoneme list with word-end / unstressed / word-start gating, `phonemelist.c:86`).

`test/parity_audit.py --variants --cap 2000` runs each variant's base-language headwords
through `G2P(variant)` and `espeak-ng -v <variant>` so the dialect's `dictrules`/`replace`/
phoneme-table layer is checked, not just the base dict:

`python test/parity_audit.py --variants --cap 2000` prints the per-variant table. No result file is committed, so this page states no figure.

**The dialect remainder is base-shared.** The lowest variants are exactly where the base
language is lowest, and the same headwords fail in the base audit: `ru-cl`/`ru-LV` reproduce
`ru` (the `a`/`ɑ` reduction plus word-initial schwa above), `es-419` reproduces `es`
(the abbreviation/letter cases), `ca-ba`/`ca-nw` reproduce `ca`. These are not
variant-layer bugs; they are the base-language fails of buckets A-C surfacing through the
voice. No variant has a fail that the base language does not.

## Prioritized path (most gain first)

1. **Phoneme-level language switch** (A) - the shared-buffer refactor so the source
   post-processor crosses the switch; recovers `nog`.
2. **`LookupDictList` letter-name / abbreviation expansion** (B) - the largest spread,
   one bounded C port covering dotted abbreviations and spelled-letter chains across ~25
   languages.
3. **Unported stress / `phonSYLLABIC` / regressive-voicing arms** (the closable slice of C)
   - `la` onset-cluster stress, `ky` leading secondary, `sr/hr/bs` voicing + syllabic-l.
4. **`numbers.c` branches + `$N` fraction** (D) - Devanagari numerals, `$N` dollar
   fraction.

The clause-tonic-ordering floor (the `pt` grave-accent vowel path, the `ru` `replace 03 a a#`
directive, the `nl` `$2`-collapse bug, the Hangul/segmentation deletions) is deterministic
and G2P-reachable, not formant synthesis, but each byte-exact fix is either blocked by the
clause-tonic-before-programs ordering (`ru`, floor #2/#3) or is a narrow, high-regression-risk
port (`pt` accent path; `nl` buggy suffix recursion under `force_compat`). Chase these only
after the buckets above, and only with the clause-level phoneme-list rework in hand.

---
[← Divergences](divergences.md) · [Home](index.md) · [API and rule compiler review →](code-review/api-rule_compiler.md)
