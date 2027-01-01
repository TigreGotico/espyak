# Usage
<!-- agent-hint
covers: how to install espyak, call G2P.phonemize and G2P.render, pick a dialect variant, use the espyak command and compare with espeak-ng
source: espyak/api.py:G2P, espyak/__main__.py, espyak/voice.py
generated: no
verify: python -c 'from espyak import G2P; g=G2P("en"); assert g.phonemize("hello world")=="həlˈəʊ wˈɜːld"; assert g.phonemize("cat",ipa=False)=="k\x27at"; assert G2P("pt-br").phonemize("dia")=="dʒˈiæ"; assert g.render("h@l\x27oU")=="həlˈəʊ"; assert G2P("es").phonemize("buenos días")=="bwˈenos ðˈias"'
see: about.md
-->

This page shows how to install `espyak`, turn text into phonemes from Python and from the shell, select a dialect and compare the output with espeak-ng.

## Example

```python
from espyak import G2P

g2p = G2P("en")                       # one translator per language: construct once, reuse
print(g2p.phonemize("hello world"))
print(g2p.phonemize("hello world", ipa=False))
print(G2P("es").phonemize("buenos días"))
```

```text
həlˈəʊ wˈɜːld
h@l'oU w'3:ld
bwˈenos ðˈias
```

## Steps

### 1. Install

```bash
uv pip install -e .        # from a clone; the espeak-ng data is bundled under espyak/data/
```

Python 3.9 or later is required. `espyak` has no runtime dependency. The espeak-ng `dictsource/`, `phsource/` and `lang/` data (about 44 MB, 117 languages with a `*_rules` file) ship under `espyak/data/` at the tag that `espyak/data/VERSION` names, so no system-wide espeak-ng is needed.

### 2. Phonemize text

`G2P(lang)` takes an espeak-ng language code (`"en"`, `"es"`, `"ru"`, `"hi"`, `"ar"`). Construction parses the rule data of that language, so construct one `G2P` for each language and reuse it.

```python
from espyak import G2P

g2p = G2P("en")
print(g2p.phonemize("read"))
print(g2p.phonemize("2024 dogs"))                # numbers expand to words, then to phonemes
print(g2p.phonemize("cat", ipa=False))           # Kirshenbaum ASCII, like espeak-ng -x
print(g2p.phonemize("cat", separator="_"))       # a separator between phonemes
print(g2p.phonemize("church", tie="͡"))           # a tie inside a multi-character phoneme
print(g2p.phonemize("read it", separator="_"))
```

```text
ɹˈiːd
tˈuː θˈaʊzənd ən twˈɛnti fˈɔː dˈɒɡz
k'at
k_ˈa_t
t͡ʃˈɜːt͡ʃ
ɹ_ˈiː_d ɪ_t
```

| Argument | Default | Effect |
| :--- | :--- | :--- |
| `text` | none | Input text. Numbers expand to words. |
| `ipa` | `True` | `True` gives Unicode IPA (`--ipa`). `False` gives Kirshenbaum ASCII (`-x`). |
| `tie` | `None` | The tie character that joins the letters of a multi-character phoneme name. |
| `separator` | `None` | The character between phonemes. Set one of `tie` and `separator`. |
| `alphabet` | `None` | The output notation. It overrides `ipa`. |

`alphabet="ipa"` and `alphabet="kirshenbaum"` need nothing more. The values `"x-sampa"`, `"arpa"`, `"lexique"`, `"cotovia"` and `"rfe"` convert the IPA output with [scriptconv](https://github.com/TigreGotico/scriptconv). Install the `scriptconv` extra for them. It needs Python 3.10 or later. Without it, `phonemize` raises `ImportError`.

```bash
uv pip install -e '.[scriptconv]'
```

```python
from espyak import G2P

print(G2P("en").phonemize("hello world", alphabet="x-sampa"))
```

```text
h@l"@U w"3:ld
```

`G2P(lang, force_compat=False)` has a second argument. `force_compat=True` reproduces espeak-ng bugs on purpose. The default engine deviates from espeak-ng only at the entries in [Divergences](divergences.md).

### 3. Render a phoneme string

`G2P.render(phoneme_string, ipa=True, tie=None, separator=None)` renders a raw espeak phoneme mnemonic string (the content of `[[...]]`) and skips the letter-to-sound rules.

```python
from espyak import G2P

print(G2P("en").render("h@l'oU"))
print(G2P("en").render("h@l'oU", ipa=False))
```

```text
həlˈəʊ
h@l'oU
```

### 4. Select a dialect

A variant code loads the same way: pass it to `G2P`. Codes are case-insensitive. espeak-ng models a sub-dialect as a small voice file. The file layers over the base language and overrides the phoneme table, the dictionary conditionals and a few post-translation phoneme substitutions (`espyak/voice.py`).

```python
from espyak import G2P

print(G2P("pt-br").phonemize("dia"))     # Brazilian palatalization of d
print(G2P("pt").phonemize("dia"))        # base Portuguese
print(G2P("en-us").phonemize("better"))  # rhotic, flapped t
print(G2P("es-419").phonemize("cielo"))  # seseo
print(G2P("es").phonemize("cielo"))
```

```text
dʒˈiæ
dˈiɐ
bˈɛɾɚ
sjˈelo
θjˈelo
```

The 22 supported variants:

| Family | Variants |
| :--- | :--- |
| en | `en-us`, `en-us-nyc`, `en-gb-scotland`, `en-gb-x-rp`, `en-gb-x-gbclan`, `en-gb-x-gbcwmd`, `en-029`, `en-shaw` |
| ca | `ca-va`, `ca-ba`, `ca-nw` |
| fr | `fr-be`, `fr-ch` |
| pt, es | `pt-br`, `es-419` |
| ru | `ru-cl`, `ru-lv` |
| vi | `vi-vn-x-central`, `vi-vn-x-south` |
| cmn, yue, fa | `cmn-latn-pinyin`, `yue-latn-jyutping`, `fa-latn` |

### 5. Use the command line

The package installs the `espyak` command.

```bash
espyak -v en "hello world"
espyak -v es "díganme"
espyak -v fr -x "bonjour"
espyak -v de --sep _ "haus"
espyak -v en --phonemes "h@l'oU"
echo "привет" | espyak -v ru -
```

```text
həlˈəʊ wˈɜːld
dˈiɣanme
bO~Z'ur
h_ˈaʊ_s
həlˈəʊ
prʲivʲˈet
```

| Flag | Effect |
| :--- | :--- |
| `-v`, `--lang` | Language or voice code. The default is `en`. |
| `-x` | Kirshenbaum output. The default is IPA. |
| `--sep SEP` | Separator between phonemes. |
| `--tie TIE` | Tie character within multi-character phonemes. |
| `--phonemes` | Treat the input as a phoneme mnemonic string (the `render` path). |
| `-` as text | Read the text from standard input. |

### 6. Compare with espeak-ng

`espyak` follows the espeak-ng 1.52.0 front end. Some outputs differ. Run both programs on the same text to check a word:

```bash
espeak-ng -q --ipa -v es "díganme"
espyak -v es "díganme"
espeak-ng -q --ipa -v es "5º"
espyak -v es "5º"
```

```text
dˈiɣanme
dˈiɣanme
kintˈo
kˈinto
```

`espyak` stresses the ordinal `5º` on another syllable, in the default engine and with `force_compat=True`. [Remaining gaps](remaining-gaps.md) lists the known differences. `test/parity_audit.py` compares every dictionary headword of each language with the espeak-ng binary and prints a per-language table. No result file is committed, so this documentation states no agreement figure. To report a difference, open an issue with the language, the input and both outputs.

## Examples

The `examples/` directory holds runnable scripts:

| Script | Shows |
| :--- | :--- |
| `basic.py` | The core `G2P(lang).phonemize(text)` call. |
| `multilingual.py` | The same call across many scripts and languages. |
| `formats.py` | IPA, Kirshenbaum, separators and ties. |
| `compare_oracle.py` | A diff of `espyak` against the `espeak-ng` binary, if installed. |

---
[Home](index.md) · [About →](about.md)
