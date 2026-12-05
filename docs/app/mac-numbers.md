# The app on a Mac: measured numbers

Measured by the smoke test of the workflow "Mac app" (`packaging/smoke/`), run 6 at commit aced819 on 2026-12-05, on GitHub's macOS 26.7.2 arm64 runner: a virtual Apple M1 with 3 cores and 7 GB of memory. A Mac of one's own (M3 and later, more cores) reads faster; these are numbers of the slowest machine the app is likely to meet, one run each. The models are those of the `models` branch at the time: layout `layout-pages-v1-inked-yolo26s-best`, reader `reader-v2-a-e020-last`.

## Reading

| Input | Size | Seconds per page | Peak memory of the engine |
|---|---|---|---|
| `page.png`, the fixture page (3 staves a system) | 2480 × 3507 px | 3.9 | 656 MB |
| `pages.pdf`, two rendered quartet pages | 4257 × 5826 px each | 10.7 | 1,685 MB |

The engine started in 0.7 to 1.2 s (until it printed its port). It stopped 0.5 to 1.4 s after the process named as its parent ended. While reading it made no connection other than to 127.0.0.1 (sampled with `lsof` every 0.2 s) and wrote nothing under HOME. The app's signature still verified after the engine had run from it. For comparison, the same Linux bundle on 8 cores of the cluster read `page.png` in 1.6 s and the PDF in 4.6 s a page.

## Same results as on Linux

Both inputs gave the expected parts, bars and notes, and MusicXML byte for byte identical to the Linux reference (`packaging/smoke/reference/`): `page.png` 3 parts, 6 bars each, 46 notes and 1 rest; `pages.pdf` 4 parts, 43 bars each, 499 notes and 159 rests.

The marks are the same within floating point noise. Of 2,251 marks on the three pages, 2,250 have a partner of the same class on Linux, with boxes within 0.04 px except one notehead whose box differs by 2.9 px (the columns its ink fills, a decision at a pixel edge) and scores within 0.005. One stem with score 0.1003, at the reader's threshold of 0.1, was kept on Linux and not on the Mac. Marks with nearly equal boxes may come out in another order on the two machines, because the canonical order sorts by the box coordinates; the smoke test matches marks by class and box, not by order.

## CoreML

With `SCORISTA_PROVIDER=coreml` the engine read `page.png` to the same marks and the same MusicXML as with the CPU, but more slowly: 4.9 s against 3.9 s, with a peak of 1,678 MB against 656 MB. The app keeps the CPU provider.
