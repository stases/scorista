# Splits

`quartets.tsv` fixes, for every string quartet score of the OpenScore corpus on disk (revision in `docs/data-manifest.md`), the part of the data it belongs to. The split is by score, never by page, and follows the owner's decision of 2026-12-04 in `docs/decisions.md`. No agent changes this file; a change needs the owner.

| Split | Meaning |
|---|---|
| `render_train` | Rendered by the generator for training |
| `render_validation` | Rendered by the generator for validation; never trained on |
| `real_validation` | The two works whose scanned pages (LEGATO quartets) serve as real validation; never rendered for training |
| `real_test_sealed` | The five works whose scanned pages are the sealed test, scored once; never opened, rendered, or used to steer anything |
| `excluded` | Not used; the reason is in the last column |

The rendered validation part takes one score in ten per composer (whole tenths), filled up to a tenth of all rendered scores with one score each from other composers that have at least two scores, drawn with a fixed seed. Other works by the composers of the real test set stay in training, because the split is by work.
