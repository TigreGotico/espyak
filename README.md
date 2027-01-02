# espyak
<!-- agent-hint
covers: what espyak does, how to install it, one quickstart and the links into docs/
source: espyak/api.py, docs/index.md
generated: no
verify: python -c 'from espyak import G2P; assert G2P("en").phonemize("hello world")=="həlˈəʊ wˈɜːld"; assert G2P("es").phonemize("buenos días")=="bwˈenos ðˈias"; assert G2P("ru").phonemize("привет")=="prʲivʲˈet"'
see: docs/index.md
-->

`espyak` is a pure-Python reimplementation of the grapheme-to-phoneme (G2P) front end of [espeak-ng](https://github.com/espeak-ng/espeak-ng). It converts text to phonemes only. It has no synthesis, no C extension and no runtime dependency. The package bundles the data of 117 languages and 22 dialect variants.

## Install

```bash
uv pip install -e .        # from a clone; the espeak-ng data (about 44 MB) is bundled
```

Python 3.9 or later is required.

## Quickstart

```python
from espyak import G2P

g2p = G2P("en")                           # one translator per language: construct once, reuse
print(g2p.phonemize("hello world"))                 # Unicode IPA
print(g2p.phonemize("hello world", ipa=False))      # Kirshenbaum ASCII
print(G2P("es").phonemize("buenos días"))
print(G2P("ru").phonemize("привет"))
```

```text
həlˈəʊ wˈɜːld
h@l'oU w'3:ld
bwˈenos ðˈias
prʲivʲˈet
```

`espyak` follows the espeak-ng 1.52.0 front end and differs from it in some outputs. For example, espeak-ng reads Spanish `5º` as `kintˈo` and `espyak` as `kˈinto`. [Usage](docs/usage.md#6-compare-with-espeak-ng) shows how to compare a word.

## Documentation

| Page | What you get there |
| :--- | :--- |
| [Index](docs/index.md) | The reading order of all pages. |
| [Usage](docs/usage.md) | The `G2P` class, dialect variants, the `espyak` command and the comparison with espeak-ng. |
| [About](docs/about.md) | The purpose, the provenance and the license. |
| [Architecture](docs/architecture.md) | The pipeline, the module map, the repository layout and the test harnesses. |
| [Divergences](docs/divergences.md) | Where the default engine differs from espeak-ng. |
| [Remaining gaps](docs/remaining-gaps.md) | The known differences in `force_compat` mode. |

`espyak` is GPL-3.0-or-later, like espeak-ng. See [LICENSE](LICENSE).
