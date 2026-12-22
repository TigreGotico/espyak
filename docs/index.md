# espyak documentation
<!-- agent-hint
covers: the reading order of the docs and one line for each page
source: docs/
generated: no
verify: diff <(find docs -name '*.md' ! -name index.md | sed 's|^docs/||' | sort) <(grep -o '([a-z0-9_/-]*\.md)' docs/index.md | tr -d '()' | sort -u)
see: ../README.md
-->

`espyak` turns text into espeak-ng phonemes in pure Python, with no native library and no runtime dependency.

## Quickstart

```bash
uv pip install -e .        # from a clone; the espeak-ng data is bundled
```

```python
from espyak import G2P

print(G2P("en").phonemize("hello world"))
print(G2P("es").phonemize("buenos días"))
```

```text
həlˈəʊ wˈɜːld
bwˈenos dˈias
```

## Pages

| Page | What you get there |
| :--- | :--- |
| [Usage](usage.md) | Install, the `G2P` class, dialect variants, the `espyak` command and a check against espeak-ng. |
| [About](about.md) | The purpose, the provenance and the license. |
| [Architecture](architecture.md) | The pipeline, the module map, the repository layout and the test harnesses. |
| [Divergences](divergences.md) | Each case where the default engine differs from espeak-ng, with its source. |
| [Remaining gaps](remaining-gaps.md) | The known differences in `force_compat` mode, grouped by cause. |
| [API and rule compiler review](code-review/api-rule_compiler.md) | A check of `api.py` and `rule_compiler.py` against the C source. |
| [Dictionary review](code-review/dictionary.md) | A check of `dictionary.py` against `dictionary.c`. |
| [Numbers and config review](code-review/numbers-config.md) | A check of number handling and language configuration against the C source. |
| [Phoneme program and render review](code-review/phoneme_program-render.md) | A check of the phoneme programs and the renderer against the C source. |
