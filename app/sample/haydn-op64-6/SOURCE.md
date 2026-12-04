# Sample bundle: Haydn, String Quartet Op. 64 No. 6

The first three of 23 pages of Joseph Haydn's String Quartet in E-flat major, Hob.III:64, Op. 64 No. 6, rendered by the generator with ground-truth labels, in bundle format version 0 (`docs/bundle-format.md`).

Source: OpenScore String Quartets, https://github.com/OpenScore/StringQuartets at commit `2614b0b2958dd1ce3f52e172a43e5f4d0e29570f`, file `scores/Haydn,_Joseph/String_Quartet_in_E-flat_major,_Hob.III64,_Op.64_No.6/sq7300376.mxl` (SHA-256 `100470e1d0ae26cb235aa892468e5d1e0403f6ddb6d5d93ce3d13d72bdd6e664`).

Licence: CC0 1.0 Universal, as stated in the corpus's `LICENSE.txt` and in the score's rights line ("OpenScore (CC0)").

Made on the cluster from the repository root, at the commit that last changed this file, with the locked environment (Verovio 6.4.1). The exporter writes only into a new or empty folder, so the old sample is removed first and this file is added afterwards:

```
uv sync --locked
rm -r app/sample/haydn-op64-6
srun -p delta -A deltausers --gres=gpu:0 -c 2 --mem=4G -t 15 \
  .venv/bin/python -m scorista.viewer.bundle \
  "$SCORISTA_DATA/openscore/StringQuartets/scores/Haydn,_Joseph/String_Quartet_in_E-flat_major,_Hob.III64,_Op.64_No.6/sq7300376.mxl" \
  --out app/sample/haydn-op64-6 --pages 1-3
```

which printed

```
pages/0001.png: 56 cells, 608 symbols, 152 noteheads, 0 position disagreements
pages/0002.png: 84 cells, 958 symbols, 258 noteheads, 0 position disagreements
pages/0003.png: 76 cells, 983 symbols, 266 noteheads, 0 position disagreements
app/sample/haydn-op64-6: 3 of 23 pages, valid
```
