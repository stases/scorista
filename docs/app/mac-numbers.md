# The app on a Mac: measured numbers

Measured by the smoke test of the workflow "Mac app" (`packaging/smoke/`), run 13 at commit 1314f91 (version 0.1.2) on 2026-12-06. The runner was GitHub's macOS 26.7.2 arm64 machine, a virtual Apple M1 with 3 cores and 7 GB of memory. A Mac of one's own (M3 and later, more cores) reads faster: these are numbers of the slowest machine the app is likely to meet, one run each. Models: layout `layout-pages-v1-inked-yolo26s-best`, reader `reader-v2-a-e033-best` (the final reader, epoch 33).

## Reading

| Input | Pages | Seconds per page | Peak memory of the engine |
|---|---|---|---|
| `page.png`, the fixture page (2480 × 3507 px, 3 staves a system) | 1 | 3.8 | 501 MB |
| `pages.pdf`, two rendered quartet pages (4257 × 5826 px) | 2 | 8.9 | 1,326 MB |
| `title-and-music.pdf`, a title page without music, then a quartet page | 2 | 5.1 | 1,173 MB |

The engine started in 0.8 to 1.1 s (until it printed its port) and stopped 0.6 to 1.1 s after the process that started it ended. While reading it made no connection other than to 127.0.0.1 (sampled with `lsof` every 0.2 s) and wrote nothing under HOME. The app's signature still verified after the engine had run from it. The title page was kept as a page without music and the MusicXML came from the music page alone. For comparison, the same Linux bundle on 8 cores of the cluster read the three inputs at 1.6, 4.3 and 2.8 s a page.

The app is 582 MB (engine 238 MB, models 73 MB, Electron 252 MB); the disk image is 278 MB.

## Same results as on Linux

All three inputs gave the expected parts, bars and notes, and MusicXML byte for byte identical to the Linux reference (`packaging/smoke/reference/`): `page.png` 3 parts of 6 bars, 46 notes and 1 rest; `pages.pdf` 4 parts of 43 bars, 499 notes and 159 rests; `title-and-music.pdf` 4 parts of 17 bars, 277 notes and 34 rests.

The marks are the same within floating point noise. Of 3,382 marks on the four music pages, 3,381 have a partner of the same class on Linux, with boxes within 1.9 px and scores within 0.009. One stem with score 0.1024, at the reader's threshold of 0.1, was kept on Linux and not on the Mac. Marks with nearly equal boxes may come out in another order on the two machines; the smoke test matches marks by class and box, not by order.

## CoreML

With `SCORISTA_PROVIDER=coreml` the engine read `page.png` to the same marks and the same MusicXML as with the CPU, but more slowly: 5.4 s against 3.8 s, with a peak of 1,634 MB against 501 MB. The app keeps the CPU provider.
