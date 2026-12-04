# To do later

Items that are decided in principle and parked. Each says what it is, why, and when it comes up. Open decisions for the owner are not here; they are in the gate reports under `docs/gates/`.

## Reader input, version 2: read one staff, answer only for that staff

Parked on 2026-12-04 by the owner ("lets wait for this"). Comes up when milestone M1 produces data from our own generator, and is compared in M3.

Background. The first detector runs (`ds2-strips-classes-yolo26s`, `ds2-strips-positions-yolo26s`) train on strips cut from DeepScoresV2: one staff, rescaled to 20 px per staff space, with 8 staff spaces of margin above and below, in windows of at most 1280 px. The labels are correct, but the cut has a weakness that shows in the logged images. Symbols of the staff above and below reach into the margin and are cut in half, and they are still training targets under their normal class (only noteheads of a neighbour staff get the class "other staff"). Long symbols at the left and right window edge are clipped too. So the model is asked to find half symbols, and each symbol near a staff boundary is a target in two strips.

Design of version 2.

1. The model sees the neighbours but answers only for its own staff. Every symbol that belongs to another staff is an ignore region: no reward and no penalty.
2. The margin stays generous. With neighbour symbols ignored, a wide margin is harmless and keeps high and low notes, slurs and dynamics of the staff whole. Before fixing the number, count how many symbols of the staff fall outside each candidate margin.
3. A long symbol cut by the window edge (slur, tie, hairpin, beam) is a target only if most of it is visible; otherwise it is an ignore region.
4. Everything else stays as in version 1 (scale, staff lines on fixed rows, split by piece, model, settings), so that the two versions can be compared.

Why it waits. Version 2 needs to know which staff owns each symbol. DeepScoresV2 does not record that for rests, beams, dynamics and the like, so owners would have to be guessed from distance. Our generator knows the owner of every symbol exactly, and it also gives the single-bar cells the plan asks for. The proper version 2 is therefore built on generator data in M1.

The rival to test against it in M3: whole-system input, where the model sees all staves of one system at once, finds every symbol once, and symbols are assigned to staves afterwards. It has no cut symbols, at the cost of larger images and smaller symbols. No published work compares the two.

A cheap test that was considered and skipped: version 2 on DeepScoresV2 with guessed owners. Run it only if the diagnostics of the first runs show that edge symbols cost a large part of the missing recall.
