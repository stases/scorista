"""One consistent revision of the document. Its expensive derived values are shared by reads."""

from collections import defaultdict
from fractions import Fraction
from functools import cached_property
from threading import RLock

from scorista import structure
from scorista.export.musicxml import tremolos
from scorista.service.project import ProjectError

from . import score as engine
from .evidence import competing_heads, sign_finding
from .operations import digest
from .reasons import TIE, cell_reasons, page_rhythm, score_reason, unique_reasons
from .replay import Reading

CHECK_KINDS = {
    "bar_duration",
    "overlap",
    "empty",
    "repaired",
    "no_head",
    "no_stem",
    "staff_onset",
    "unused_note_mark",
    "weak_notehead",
    "weak_beam",
    "weak_tremolo",
    "weak_fermata",
}
SCORE_REASONS = {"parts", "hidden staves", "tie", "transposition", "tremolo"}


def ops_for(log, pid):
    return [
        (t["id"], i, op)
        for t in log["transactions"]
        for i, op in enumerate(t["ops"])
        if op.get("page") == pid
    ]


def ref(cell):
    return {k: cell[k] for k in ("page", "cell")}


def _ranges(indices):
    result = []
    for i in sorted(set(indices)):
        if result and result[-1][1] == i - 1:
            result[-1][1] = i
        else:
            result.append([i, i])
    return result


class Snapshot:
    def __init__(self, project, title, log, base, effective, assemblies, pixels, text_reader):
        self.project = project
        self.title = title
        self.log = log
        self.base = base
        self.effective = effective
        self.assemblies = assemblies
        self.pixels = pixels
        self.text_reader = text_reader
        self.readings = {}
        self.digests = {}
        self.lock = RLock()

    @property
    def revision(self):
        return self.log["revision"]

    @property
    def settings(self):
        return self.log["settings"]

    def reading(self, pid):
        with self.lock:
            if pid not in self.readings:
                self.readings[pid] = self.replay(pid)
            return self.readings[pid]

    def replay(self, pid):
        return Reading(
            self.base[pid],
            ops_for(self.log, pid),
            self.assemblies,
            lambda: self.pixels(pid)[1],
            self.whole_lengths.get(pid),
        )

    @cached_property
    def whole_cells(self):
        cells = defaultdict(set)
        for tx in self.log["transactions"]:
            for op in tx["ops"]:
                if op["op"] == "event.insert" and op["value"].get("whole_bar"):
                    cells[op["page"]].add(op["value"]["cell"])
                elif op["op"] == "cell.restore":
                    cells[op["page"]].discard(op["target"])
        return {pid: ids for pid, ids in cells.items() if ids}

    @cached_property
    def whole_lengths(self):
        if not self.whole_cells:
            return {}
        # Meter belongs to the stitched score, and can come from an earlier page,
        # another staff or a score.change in this batch. First resolve those signs,
        # then replay the voice with its actual rest length (including onset shifts).
        provisional = self._with_files(self.log, self.base)
        provisional.whole_lengths = {}
        for pid in self.base:
            if ops_for(self.log, pid):
                provisional.effective[pid] = provisional.reading(pid).files
        score = provisional.stitched()
        lengths = defaultdict(dict)
        for k, pid in enumerate(self.base):
            for cid in self.whole_cells.get(pid, ()):
                if location := score.cells.get((k, cid)):
                    part, staff, bar, _ = location
                    _, _, meter = engine.signs(score, part, bar, staff)
                    if meter:
                        lengths[pid][cid] = Fraction(meter["beats"], meter["beat_type"])
        return lengths

    def _with_files(self, log, files):
        return Snapshot(
            self.project,
            self.title,
            log,
            self.base,
            dict(files),
            self.assemblies,
            self.pixels,
            self.text_reader,
        )

    @cached_property
    def original(self):
        if not self.log["transactions"]:
            return self
        return self._with_files({**self.log, "transactions": [], "cursor": None}, self.base)

    def after(self, log, pages, appended=None):
        new = self._with_files(log, self.effective)
        new.original = self.original
        new.readings = dict(self.readings)
        if (
            not pages
            and log["transactions"] == self.log["transactions"]
            and new.settings == self.settings
        ):
            return new
        for pid in (pages | new.whole_cells.keys()) & self.base.keys():
            ops = (
                [
                    (appended["id"], i, op)
                    for i, op in enumerate(appended["ops"])
                    if op.get("page") == pid
                ]
                if appended
                else []
            )
            if (
                pid not in new.whole_cells
                and ops
                and all(op["op"] in ("note.position", "note.accidental") for _, _, op in ops)
            ):
                r = self.reading(pid).with_pitches(ops)
            else:
                r = new.replay(pid)
            new.readings[pid] = r
            new.effective[pid] = r.files
        return new

    @cached_property
    def pages(self):
        return [
            (
                pid,
                f["layout"],
                f["events"],
                self.text_reader(pid, f["layout"], f["text"]),
                f["symbols"],
            )
            for pid, f in self.effective.items()
        ]

    def effective_pages(self):
        return self.pages

    @cached_property
    def answers(self):
        return engine.staff_answers(self.log)

    @cached_property
    def overrides(self):
        return engine.overrides(self.effective, self.reading, self.log, self.answers)

    def stitched(self):
        with self.lock:
            if not hasattr(self, "_score"):
                overrides = self.overrides
                pages = []
                for pid, layout, events, text, symbols in self.pages:
                    if self.log["transactions"] and any("signs" not in c for c in events["cells"]):
                        events = self.reading(pid).score_events(events, overrides.get("changes"))
                    pages.append((layout, events, text, symbols))
                self._score = engine.build(pages, overrides)
            return self._score

    @cached_property
    def reviews(self):
        reviews = {}
        for tx in self.log["transactions"]:
            for op in tx["ops"]:
                if op["op"] == "review.set":
                    reviews[op["target"]["page"], op["target"]["cell"]] = op.get("digest")
        return reviews

    def cell_digest(self, pid, cid):
        if (pid, cid) in self.digests:
            return self.digests[pid, cid]
        score = self.stitched()
        k = list(self.effective).index(pid)
        mapping = score.cells.get((k, cid))
        if not mapping:
            raise ProjectError("This cell has no bar in the score")
        part, staff, bar, count = mapping
        values = [
            engine.helpers().digest(score, part, index, staff) for index in range(bar, bar + count)
        ]
        self.digests[pid, cid] = values[0] if count == 1 else digest(values)
        return self.digests[pid, cid]

    @cached_property
    def score_findings(self):
        """A missing instrument name is one issue, even on a hundred-page score.

        Keep findings anchored to a bar in the review queue. Show the rest once,
        including an uncertain transposition that affects an entire part.
        """
        notices, local = [], []
        score = self.stitched()
        names = {p["id"]: p["name"] or f"Part {i}" for i, p in enumerate(score["parts"], 1)}
        for flag in score["flags"]:
            if flag["kind"] not in SCORE_REASONS or not (reason := score_reason(flag)):
                continue
            if flag["bar"] is not None:
                local.append((flag, reason))
            else:
                name = names.get(flag["part"])
                if name and name not in reason["text"]:
                    reason["text"] = f"{name} · {reason['text']}"
                notices.append(reason)
        for measure in score["measures"]:
            if tremolos(measure["events"])[2]:
                flag = dict(kind="tremolo", bar=measure["bar"], part=measure["part"], detail="")
                local.append((flag, score_reason(flag)))
        return unique_reasons(notices), local

    @cached_property
    def regrouped(self):
        """Rows whose simultaneous neighbours changed, including the upper half of a join."""
        if not any(
            op["op"] == "structure.break" for tx in self.log["transactions"] for op in tx["ops"]
        ):
            return set()

        def memberships(score):
            groups = {}
            for system in score.systems:
                staff_ids = tuple(row["staff_id"] for row in system["staves"])
                for sid in staff_ids:
                    groups[system["page"], sid] = staff_ids
            return groups

        before = memberships(self.original.stitched())
        after = memberships(self.stitched())
        return {key for key, group in after.items() if before.get(key) != group}

    @cached_property
    def cells(self):
        score = self.stitched()
        assigned = {(item["page"], item["staff"]) for item in self.overrides.get("staff_map", [])}
        named = {(item["page"], item["staff"]) for item in self.overrides.get("names", [])}
        named_parts = set()
        for (page, cid), (part, *_) in score.cells.items():
            pid = self.pages[page][0]
            if (page, self.reading(pid).idx.cells[cid]["staff"]) in named:
                named_parts.add(part)
        changes = defaultdict(list)
        for change in self.overrides.get("changes", []):
            changes[change["page"], change["cell"]].append(change)
        # Score note ids are global, but noteheads and the input note ids belong to one page.
        unresolved = {
            score.sources[n["id"]]
            for m in score["measures"]
            for e in m["events"]
            for n in e["notes"]
            if n["tie_to"] == "unresolved" and n["id"] in score.sources
        }
        _, score_flags = self.score_findings
        systems = {
            (s["page"], row["staff_id"]): s["system"] for s in score.systems for row in s["staves"]
        }
        active = defaultdict(dict)
        result = []
        for k, (pid, f) in enumerate(self.effective.items()):
            r = self.reading(pid)
            reasons = defaultdict(list)
            for flag in (f["flags"] or {}).get("flags", []):
                if (item := sign_finding(r, flag)) and item["kind"] in CHECK_KINDS:
                    reasons[item["cell"]].append(item)
            for cid, c in r.idx.cells.items():
                if (k, cid) not in score.cells:
                    continue
                part, staff, bar, count = score.cells[k, cid]
                signs = r.cells.get(cid, {}).get("signs", r.legacy_signs.get(cid, []))
                scope = active[part, staff]
                for sign in signs:
                    if sign["onset"] == "0" and scope.get(sign["kind"]) == "next":
                        scope.pop(sign["kind"])
                for change in changes[k, cid]:
                    scope[change["kind"]] = change["through"]
                edited = bool(
                    scope
                    or cid in r.edited
                    or part in named_parts
                    or (k, c["staff"]) in assigned
                    or (k, c["staff"]) in self.regrouped
                )
                for sign in signs:
                    if sign["onset"] != "0" and scope.get(sign["kind"]) == "next":
                        scope.pop(sign["kind"])
                digest = self.reviews.get((pid, cid))
                checked = bool(digest and self.cell_digest(pid, cid) == digest)
                events = r.cells.get(cid, {}).get("events", [])
                for pair in competing_heads(r, events):
                    reasons[cid].append(
                        dict(
                            kind="duplicate_notehead",
                            text="Two notes share the same spot. Check for a unison.",
                            marks=[n["head"] for n in pair],
                        )
                    )
                ties = []
                for e in events:
                    for n in e["notes"]:
                        if (k, n["id"]) in unresolved:
                            head = n.get("head") or r.links.get(n["id"], {}).get("head")
                            ties.append(dict(kind="tie", text=TIE, marks=[head] if head else []))
                related = [
                    reason
                    for flag, reason in score_flags
                    if flag["part"] in (None, part) and bar <= flag["bar"] < bar + count
                ]
                duration, length_reason = engine.helpers().bar_duration(score, part, bar, staff)
                # The original page comparison no longer applies after a split or join.
                if count == 1 and not length_reason and (k, c["staff"]) not in self.regrouped:
                    length_reason = page_rhythm(duration, r.cells.get(cid, {}), reasons[cid])
                why = cell_reasons(events, reasons[cid], length_reason, ties, related)
                xs, ys = zip(*r.idx.cell_region(cid), strict=True)
                result.append(
                    dict(
                        page=pid,
                        cell=cid,
                        part=part,
                        staff=staff,
                        bar=bar,
                        bars=count,
                        staff_id=c["staff"],
                        system_id=systems.get((k, c["staff"]), r.idx.staff_system[c["staff"]]),
                        box=[min(xs), min(ys), max(xs), max(ys)],
                        reasons=why,
                        checked=checked,
                        expired=bool(digest and not checked),
                        edited=edited,
                    )
                )
        return result

    @property
    def parts(self):
        return self.structure["parts"]

    @cached_property
    def bars(self):
        result = []
        for b in self.stitched()["bars"]:
            c = next((c for c in self.cells if c["bar"] <= b["index"] < c["bar"] + c["bars"]), None)
            if c:
                result.append(
                    dict(
                        index=b["index"], number=b["number"], page=c["page"], system=c["system_id"]
                    )
                )
        return result

    @cached_property
    def cells_by_bar(self):
        groups = defaultdict(list)
        for c in self.cells:
            for index in range(c["bar"], c["bar"] + c["bars"]):
                groups[c["part"], index].append(c)
        return groups

    def bar_cells(self, part, bar):
        if not any(p["id"] == part for p in self.parts) or not 0 <= bar < len(self.bars):
            raise ProjectError("Unknown part or bar")
        return self.cells_by_bar.get((part, bar), [])

    def cursor(self):
        cursor = self.log["cursor"]
        if cursor:
            for c in self.cells:
                if ref(c) == cursor["cell"]:
                    # The printed cell survives a split or join. Its former part may now
                    # exist on a different row or be silent in the new bar.
                    result = dict(part=c["part"], bar=c["bar"], order=cursor["order"])
                    if "staff" in cursor:
                        result["staff"] = c["staff"]
                    return result
        return None

    @cached_property
    def structure(self):
        from scorista.service.structure import structure_view

        return structure_view(self)

    @property
    def questions(self):
        return len(self.structure["questions"])

    def document(self, classes):
        def label(stack):
            return {"label": stack[-1]["label"]} if stack else None

        return dict(
            revision=self.revision,
            title=self.title,
            settings=self.settings,
            undo=label(self.log["transactions"]),
            redo=label(self.log["undone"]),
            parts=self.parts,
            bars=self.bars,
            cells=self.cells,
            progress={"checked": sum(c["checked"] for c in self.cells), "total": len(self.cells)},
            notices=self.score_findings[0],
            questions=self.questions,
            structure_first=bool(self.questions),
            classes=classes,
            cursor=self.cursor(),
        )

    def summary(self):
        parts, manifest = [], {}
        for p in self.parts:
            groups = {"checked": [], "unchecked": [], "doubtful": [], "edited": []}
            for bar in self.bars:
                cells = self.bar_cells(p["id"], bar["index"])
                if not cells:
                    continue
                index = bar["index"]
                groups["checked" if all(c["checked"] for c in cells) else "unchecked"].append(index)
                if any(c["reasons"] and not c["checked"] for c in cells):
                    groups["doubtful"].append(index)
                if any(c["edited"] for c in cells):
                    groups["edited"].append(index)
            printed = {}
            manifest[p["id"]] = {}
            for key, indices in groups.items():
                spans = _ranges(indices)
                manifest[p["id"]][key] = [[a + 1, b + 1] for a, b in spans]
                if key != "edited":
                    printed[key] = [
                        self.bars[a]["number"]
                        if a == b
                        else f"{self.bars[a]['number']}–{self.bars[b]['number']}"
                        for a, b in spans
                    ]
            parts.append(dict(id=p["id"], name=p["name"], **printed))
        summary = dict(
            revision=self.revision,
            checked=sum(c["checked"] for c in self.cells),
            total=len(self.cells),
            doubtful=sum(bool(c["reasons"]) and not c["checked"] for c in self.cells),
            edited=sum(c["edited"] for c in self.cells),
            notices=self.score_findings[0],
            questions=self.questions,
            systems_joined=structure.joined_places(self.stitched()),
            parts=parts,
        )
        # The export identifies the active history tip. Undo and redo restore its bytes.
        tip = self.log["transactions"][-1:] or [{"id": "t0"}]
        return summary, dict(
            version=1,
            revision=int(tip[0]["id"][1:]),
            goal="notes",
            parts=manifest,
            questions_open=self.questions,
            systems_joined=summary["systems_joined"],
        )
