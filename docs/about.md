# About espyak
<!-- agent-hint
covers: why espyak exists, how the code was written, and its license
source: README.md, NOTICE.md, LICENSE, pyproject.toml
generated: no
verify: test -f LICENSE && test -f NOTICE.md && grep -q 'GPL-3.0-or-later' pyproject.toml
see: architecture.md
-->

This page states why `espyak` exists, how the code was written and under which license it ships.

## Purpose

`espyak` is a pure-Python reimplementation of the grapheme-to-phoneme (G2P) front end of [espeak-ng](https://github.com/espeak-ng/espeak-ng). It converts text to phonemes only. It makes no audio, has no C extension and has no runtime dependency.

A project that needs espeak-ng phonemes gets them without the native library. There is nothing to start as a subprocess and no extension to build, and the rules stay readable and patchable in Python. [phoonnx](https://github.com/TigreGotico/phoonnx) uses it as a backend.

## Provenance

`espyak` is an AI-assisted port. An AI coding assistant wrote the Python after it read and instrumented the espeak-ng C source. Human review has been minimal. The code is not an independent clean-room implementation.

## License

`espyak` is GPL-3.0-or-later, the same license as espeak-ng. It derives from espeak-ng and bundles its data under `espyak/data/`. [`LICENSE`](../LICENSE) holds the text and [`NOTICE.md`](../NOTICE.md) lists the notices.

---
[← Usage](usage.md) · [Home](index.md) · [Architecture →](architecture.md)
