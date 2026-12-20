# `phi` Open-Research Preprint & Peer-Review Bundle

**Title:** `phi`: One Recursive Primitive, Three Vertices, and an Empirical Anatomy of Minimal AI Agent Harnesses
**Author:** Adrian Matias (`2026-12-17`, Preprint `v0.2`, commit `c235e2c`)
**License:** MITNC-1.0 (code, paper text and figures; see [`../LICENSE`](../LICENSE))

## Files

| file | role |
|---|---|
| [`paper.tex`](paper.tex) | Standard TeX Live / Overleaf LaTeX source (static syntax and BibTeX verified locally; run one `pdflatex` + `bibtex` pass on a TeX Live host before arXiv upload) |
| [`references.bib`](references.bib) | Verified BibTeX bibliography (16 references, verified arXiv IDs and publication metadata) |
| [`index.html`](index.html) | Self-contained open-access academic HTML preprint with inline vector figures and citation meta tags |
| [`phi-paper.pdf`](phi-paper.pdf) | Print-ready PDF preprint (A4 scholarly layout, compiled from `index.html` via headless Chromium; re-compilable from `paper.tex` on any TeX Live host) |
| [`figures/`](figures/) | Four publication-grade vector figures (`.svg` + 2x `.png`) covering architecture (`2,803` kernel LOC), cost anatomy / `c11`, R8-J leaderboard (`c15`-`c17`), and the completed 5-competitor Terminal-Bench 5.0 Slice 3 `#1` tie + closed-loop `c17`-`c20` frontier |
| [`../CITATION.cff`](../CITATION.cff) | Machine-readable Citation File Format v1.2.0 metadata (`v0.2.0`, commit `c235e2c`) |

## Publishing & Indexing Path (Zenodo, arXiv, Hugging Face Papers, `paperswithcode.co`)

1. **Instant citable DOI + public PDF (no endorsement gate): Zenodo**
   - Connect `github.com/adrianmatias/phi` to [Zenodo](https://zenodo.org/) (or upload `phi-paper.pdf` + `paper.tex` + `references.bib` + `figures/` as a Preprint linked to release tag `v0.2.0`).
   - Mint a persistent DOI immediately and add it to `CITATION.cff`.
2. **arXiv (`cs.SE` primary, `cs.AI` cross-list) -> Hugging Face Papers -> `paperswithcode.co`**
   - Package a clean tarball: `tar czf phi-arxiv-v0.2.tar.gz -C paper paper.tex references.bib figures/*.png`
   - Note: `pdflatex` is not installed on this workstation, so run one `pdflatex` + `bibtex` check on Overleaf or arXiv's preview compiler before final arXiv submission.
   - Once the arXiv ID is live, submit it at `https://huggingface.co/papers/submit` (which `paperswithcode.co` automatically indexes) and attach `https://github.com/adrianmatias/phi` as the official code repository.
   - Before arXiv endorsement clears, `https://paperswithcode.co/submit` also accepts a direct paper URL (such as the Zenodo DOI page or raw GitHub/Pages PDF URL).
3. **Open peer review (live, versioned, falsifier-driven)**
   - External researchers and practitioners can open a GitHub Issue or Pull Request tagged `peer-review` referencing exact `section`, `table`, `path:line`, or conjecture ID (`c7`-`c9`, `c12`-`c15`, `c18`, `c20`).
   - Every evidence-backed finding receives a public disposition (`accepted`, `accepted-and-deferred`, or `rejected` with counter-evidence) and updates `wiki/conjectures.md` when a falsifier trips.

## Local Verification & Reproducibility

```bash
uv run python -m ci gates          # 13/13 deterministic gates
uv run python -m ci gates --prove  # 13/13 mutation witnesses
```

All benchmark raw logs cited in the paper live verbatim under `wiki/benchmarks/` (`357` JSONL rows across 10 benchmark files plus the 234-run OOF study in `wiki/benchmarks/2026-12-14-oof-benchmark.md`; 587 completed live runs plus 8 rolled-back `c16` ablation trials = 595 total).
