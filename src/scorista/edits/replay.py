"""Replay a page from its immutable model reading. All timing uses whole-note fractions."""

from collections import defaultdict
from copy import copy, deepcopy
from fractions import Fraction
from threading import Lock

from scorista.formats import LayoutIndex
from scorista.formats.schema import READ_FIELDS, family
from scorista.formats.validate import _check_obj, _inside, _note_key
from scorista.pipeline import downstream, edit
from scorista.pipeline.layout import all_ids
from scorista.pipeline.marks import relink
from scorista.service.project import ProjectError

from .operations import TYPES, digest


class Assemblies:
    """Bounded cache of mark readings. Entries are never edited in place."""

    def __init__(self):
        self.cache = {}
        self.lock = Lock()

    def get(self, layout, symbols):
        key = digest([layout, symbols])
        with self.lock:
            if key not in self.cache:
                if len(self.cache) >= 16:
                    del self.cache[next(iter(self.cache))]
                self.cache[key] = downstream.assemble_page(layout, symbols)
            return self.cache[key]


def _legacy_links(events, assembly):
    """Early files give exact pitches without ink links. Pair only corresponding events."""
    links = {}
    read = {c["cell"]: c["events"] for c in assembly["cells"]}
    for cell in events["cells"]:
        peers = read.get(cell["cell"], [])
        for e in cell["events"]:
            candidates = [
                p
                for p in peers
                if all(p[k] == e[k] for k in ("onset", "voice", "kind", "grace"))
                and len(p["notes"]) == len(e["notes"])
            ]
            if len(candidates) == 1:
                peer = candidates[0]
                links[e["id"]] = peer
                for n, matched in zip(e["notes"], peer["notes"], strict=True):
                    links[n["id"]] = matched
    return links


def _note(value):
    return {
        "id": value["id"],
        "step": None,
        "alter": None,
        "octave": None,
        "tie": False,
        "position": value["position"],
        "accidental": value["accidental"],
        "head": None,
    }


def _duration(value, tuplet=None):
    base = Fraction(1, 2 ** TYPES.index(value["type"]))
    length = base * (2 - Fraction(1, 2 ** value["dots"]))
    return length * Fraction(tuplet["normal"], tuplet["actual"]) if tuplet else length


def _tremolo(e):
    return (e.get("tremolo") or {}).get("type")


def _partner(events, e):
    """The other note of the two-note tremolo `e` starts or ends: the neighbouring note of its
    voice that carries the other end, or None."""
    other_end = {"start": "stop", "stop": "start"}.get(_tremolo(e))
    if e["grace"] or other_end is None:
        return None
    voice = [x for x in events if x["voice"] == e["voice"]]
    i = voice.index(e) + (1 if other_end == "stop" else -1)
    if 0 <= i < len(voice) and _tremolo(voice[i]) == other_end:
        other = voice[i]
        if not other["grace"] and other["kind"] == e["kind"] == "note":
            return other
    return None


def partner_key(reading, eid):
    """Anchor a pair to both printed events. Reassembly must never choose a new neighbour."""
    cid, e, _ = reading.keys[reading.event_keys[eid]]
    other = _partner(reading.cells[cid]["events"], e)
    return reading.event_keys.get(other["id"]) if other else None


def _keep_order(e):
    e.update({k: e.pop(k) for k in READ_FIELDS if k in e})


def _shift(events, first, voice, delta):
    for e in events[first:]:
        if e["voice"] == voice:
            e["onset"] = str(max(0, Fraction(e["onset"]) + delta))


def _event_order(e):
    return Fraction(e["onset"]), e["voice"], not e["grace"]


class Reading:
    def __init__(self, base, ops, assembly, ink, bar_lengths=None):
        self.files = dict(base)
        self.bar_lengths = bar_lengths or {}
        self.model_marks = {m["id"] for m in base["symbols"]["marks"]}
        layout, symbols = base["layout"], base["symbols"]
        self.edited = set()
        self.fields = defaultdict(set)
        self.unresolved = []
        self.aliases = {}
        self.links = {}
        self.legacy_signs = {}
        self.created = set()
        self.ties = {}
        self.locations = {
            prefix + m["id"]: m["cell"] for m in base["symbols"]["marks"] for prefix in ("h:", "r:")
        }
        for _, _, op in ops:
            if op["op"] == "barline.move":
                layout = self._barline(layout, op, ink)
        if layout is not base["layout"]:
            symbols = {**symbols, "marks": relink(layout, symbols["marks"])}
        for _, _, op in ops:
            if op["op"].startswith("mark."):
                symbols = self._mark(symbols, layout, op, ink)
        self.files.update(layout=layout, symbols=symbols)
        self.idx = LayoutIndex(layout)
        self.marks = {m["id"]: m for m in symbols["marks"]}
        reassembled = layout != base["layout"] or symbols != base["symbols"]
        events = assembly.get(layout, symbols) if reassembled else base["events"]
        if any(
            "marks" not in e and not e["id"].startswith("u")
            for c in events["cells"]
            for e in c["events"]
        ):
            assembled = assembly.get(layout, symbols)
            self.links = _legacy_links(events, assembled)
            self.legacy_signs = {c["cell"]: c["signs"] for c in assembled["cells"] if "signs" in c}
        self.origin = events
        event_ops = [row for row in ops if row[2]["op"].startswith(("note.", "event."))]
        self.events = deepcopy(events) if event_ops else events
        self.cells = {c["cell"]: c for c in self.events["cells"]}
        self._index()
        # A made-rest event remains selectable by its original ink.
        self.aliases = dict(self.event_keys)
        if any(op["op"] == "cell.restore" for _, _, op in ops):
            event_ops = self._after_restores(ops, base, assembly, ink)
        for tx, i, op in event_ops:
            if op["op"] != "note.tie":
                self._apply(tx, i, op)
        for tx, i, op in event_ops:
            if op["op"] == "note.tie":
                found = self.keys.get(op["target"])
                if found and found[2]:
                    self.edited.add(found[0])
                    self.fields[found[2]["id"]].add("tie")
                    self.ties[found[2]["id"]] = op["value"]
                else:
                    self._dormant(tx, i, op["target"])
        if self.events != events:
            ids = {n["id"] for c in self.cells.values() for e in c["events"] for n in e["notes"]}
            for cell in self.cells.values():
                for span in cell.get("spans", []):
                    for endpoint in ("start", "end"):
                        if span[endpoint] not in ids:
                            span[endpoint] = None
            edit.add_editor(self.events)
        self._index()
        self.files["events"] = self.events
        if reassembled or self._check_inputs(self.events) != self._check_inputs(events):
            self._checks()

    @staticmethod
    def _event_cells(ops, locations):
        # A later op can name a user tone even after that tone has been removed.
        for j, row in enumerate(ops):
            op = row[2]
            kind = op["op"]
            if not kind.startswith(("note.", "event.")):
                continue
            cell = locations.get(op.get("target"))
            if kind == "event.insert":
                value = op["value"]
                cell = value["cell"]
                for item in [value, *value["notes"]]:
                    locations["u:" + item["id"]] = cell
            elif kind == "note.add":
                locations["u:" + op["value"]["id"]] = cell
            yield j, cell, row

    def _after_restores(self, ops, base, assembly, ink):
        # Release the corrections that belonged to the cell when the user restored it.
        # A subsequent mark or barline move must not bring a released pitch back.
        ink_ops, restores = [], defaultdict(dict)
        for j, row in enumerate(ops):
            op = row[2]
            if op["op"] == "cell.restore":
                restores[len(ink_ops)][op["target"]] = j
            elif op["op"].startswith("mark.") or op["op"] == "barline.move":
                ink_ops.append(row)
        current = list(self._event_cells(ops, self.locations))
        released = set()
        for count, cutoffs in restores.items():
            rows = current
            if count < len(ink_ops):
                prior = Reading(base, ink_ops[:count], assembly, ink)
                rows = self._event_cells(ops, prior.locations)
            released.update(j for j, cid, _ in rows if j < cutoffs.get(cid, -1))
        return [row for j, _, row in current if j not in released]

    @staticmethod
    def _check_inputs(events):
        # The checks consume ink links (including the lowest head), rhythm and span ends.
        # Neither a pitch value nor an articulation on an event participates in a check.
        return [
            (
                c["cell"],
                c.get("length"),
                c.get("signs"),
                c.get("spans"),
                [
                    (
                        e["onset"],
                        e["duration"],
                        e["voice"],
                        e["grace"],
                        e.get("marks"),
                        [n.get("head") for n in e["notes"]],
                    )
                    for e in c["events"]
                ],
            )
            for c in events["cells"]
        ]

    def _checks(self):
        layout, symbols = self.files["layout"], self.files["symbols"]
        self.files["flags"] = {
            "page": layout["page"],
            "flags": downstream.flags(layout, symbols, self.events),
        }

    def with_pitches(self, ops):
        """Append pitch/accidental edits to an immutable reading, without re-reading its ink."""
        new = copy(self)
        new.files = dict(self.files)
        new.events = deepcopy(self.events)
        new.cells = {c["cell"]: c for c in new.events["cells"]}
        new.edited = set(self.edited)
        new.fields = deepcopy(self.fields)
        new.locations = dict(self.locations)
        new.unresolved = list(self.unresolved)
        new._index()
        for tx, i, op in ops:
            new._apply(tx, i, op)
        if new.events["cells"] == self.origin["cells"]:
            new.events["edited_by"] = list(self.origin["edited_by"])
        else:
            edit.add_editor(new.events)
        new.files["events"] = new.events
        new._index()
        if self._check_inputs(new.events) != self._check_inputs(self.events):
            new._checks()
        return new

    def score_events(self, events, sign_changes):
        """Supply old pitch-only files with the same signs the stitcher recovers from ink.

        For an explicit clef/key override, the stitcher also needs each affected note's
        staff position. Keep its supplied pitch for bars outside the override.
        """
        if not self.legacy_signs:
            return events
        cells = []
        for c in events["cells"]:
            entry = {**c, "signs": c.get("signs", self.legacy_signs.get(c["cell"], []))}
            if sign_changes:
                entry["events"] = [
                    {
                        **e,
                        "notes": [
                            {**self.links.get(n["id"], {}), **n, "head": n.get("head")}
                            for n in e["notes"]
                        ],
                    }
                    for e in c["events"]
                ]
            cells.append(entry)
        return {**events, "cells": cells}

    def _index(self):
        self.keys = {}
        self.by_id = {}
        self.event_keys = {}
        self.note_keys = {}
        for cid, c in self.cells.items():
            for e in c["events"]:
                eid = e["id"]
                self.by_id[eid] = e
                possible = []
                for n in e["notes"]:
                    nid = n["id"]
                    self.by_id[nid] = n
                    head = n.get("head") or self.links.get(nid, {}).get("head")
                    if not head and nid not in self.created:
                        continue
                    key = "h:" + head if head else "u:" + nid
                    self.keys[key] = cid, e, n
                    self.locations[key] = cid
                    self.note_keys[nid] = key
                    possible.append(key)
                marks = e.get("marks", self.links.get(eid, {}).get("marks", []))
                possible += [
                    "r:" + m
                    for m in marks
                    if family(self.marks.get(m, {}).get("cls", "")) == "rest"
                ]
                if eid in self.created:
                    possible.insert(0, "u:" + eid)
                key = next(iter(possible), self.aliases.get(eid))
                if key is None:
                    continue
                self.keys.setdefault(key, (cid, e, None))
                self.event_keys[eid] = key
                self.locations[key] = cid

    def _barline(self, layout, op, ink):
        idx = LayoutIndex(layout)
        bar = idx.barlines.get(op["target"])
        if bar is None:
            raise ProjectError("Unknown barline")
        changes = {c["staff"]: round(c["x"], 2) for c in op["value"]["crossings"]}
        if len(changes) != len(op["value"]["crossings"]) or changes.keys() - {
            c["staff"] for c in bar["crossings"]
        }:
            raise ProjectError("The barline must cross each named staff once")
        new = deepcopy(layout)
        b = LayoutIndex(new).barlines[bar["id"]]
        for c in b["crossings"]:
            c["x"] = changes.get(c["staff"], c["x"])
        moved = LayoutIndex(new)
        if any(left >= right for cid in idx.cells for left, right in [moved.cell_x_range(cid)]):
            raise ProjectError("A barline cannot cross the neighbouring barline")
        if b == bar:
            return layout
        self.edited.update(
            c["id"]
            for c in layout["cells"]
            if c["staff"] in changes and bar["id"] in (c["left"], c["right"])
        )
        mask = ink()
        new, _ = edit.apply_layout_edit(layout, new, mask)
        problems = _check_obj(new, "layout.json", size=mask.shape[::-1])
        if problems:
            raise ProjectError("Invalid barline", problems)
        return new

    def _mark(self, symbols, layout, op, ink):
        kind, mid = op["op"], op.get("target")
        marks = list(symbols["marks"])
        v = op.get("value")
        mask = ink()
        if kind in ("mark.add", "mark.move"):
            if not _inside(v["box"], mask.shape[::-1]):
                raise ProjectError("The mark must fit on the page")
            v = {**v, "box": [round(x, 2) for x in v["box"]]}
        if kind == "mark.add":
            mid = v["id"]
            if mid in self.model_marks or mid in self.created or mid in all_ids(layout):
                raise ProjectError("The mark id is already in use")
            marks.append({**v, "position": None, "geometry": None})
            self.created.add(mid)
        else:
            index = next((i for i, m in enumerate(marks) if m["id"] == mid), None)
            if index is None:
                return symbols
            old = marks[index]
            if kind == "mark.delete":
                marks.pop(index)
            else:
                changes = {"cls": v} if kind == "mark.class" else v
                if all(old[k] == x for k, x in changes.items()):
                    return symbols
                marks[index] = {**old, **changes, "geometry": None, "position": None, "open": []}
            self.locations["h:" + mid] = self.locations["r:" + mid] = old["cell"]
            if old["cell"]:
                self.edited.add(old["cell"])
        new = edit.apply_symbols_edit(symbols, {**symbols, "marks": marks}, layout, mask, None)
        problems = _check_obj(new, "symbols.json")
        if problems:
            raise ProjectError("Invalid mark", problems)
        for m in new["marks"]:
            if m["id"] == mid and not _inside(m["box"], mask.shape[::-1]):
                raise ProjectError("The mark must fit on the page")
            if m["id"] == mid and m["cell"]:
                self.edited.add(m["cell"])
                self.locations["h:" + mid] = self.locations["r:" + mid] = m["cell"]
        return new

    def _dormant(self, tx, i, key, cid=None):
        self.unresolved.append(
            (
                cid or self.locations.get(key),
                {"transaction": tx, "op": i, "text": "The original note or rest is missing."},
            )
        )

    def _insert(self, tx, i, v):
        cid, voice, before = v["cell"], v["voice"], v["before"]
        for uid in (v["id"], *(n["id"] for n in v["notes"])):
            self.locations["u:" + uid] = cid
        if cid not in self.idx.cells:
            self._dormant(tx, i, before, cid)
            return
        if cid not in self.cells:
            if before is not None:
                self._dormant(tx, i, before, cid)
                return
            c = {"cell": cid, "events": []}
            self.cells[cid] = c
            self.events["cells"] = [self.cells[k] for k in self.idx.cells if k in self.cells]
        evs = self.cells[cid]["events"]
        if before is None:
            onset = max(
                (
                    Fraction(e["onset"]) + (0 if e["grace"] else Fraction(e["duration"]))
                    for e in evs
                    if e["voice"] == voice
                ),
                default=0,
            )
            index = len(evs)
        else:
            found = self.keys.get(before)
            if not found or found[0] != cid or found[1]["voice"] != voice:
                self._dormant(tx, i, before, cid)
                return
            index = evs.index(found[1])
            onset = found[1]["onset"]
        ids = [v["id"], *(n["id"] for n in v["notes"])]
        self._reserve(ids)
        whole = v.get("whole_bar", False)
        length = Fraction(self.bar_lengths.get(cid, "1")) if whole else _duration(v)
        _shift(evs, index, voice, length)
        e = {
            "id": v["id"],
            "kind": v["kind"],
            "onset": str(onset),
            "duration": str(length),
            "voice": voice,
            "grace": False,
            "visible": True,
            "notes": sorted(map(_note, v["notes"]), key=_note_key),
            "articulations": [],
            "type": None if whole else v["type"],
            "dots": 0 if whole else v["dots"],
            **({"whole_bars": 1} if whole else {}),
            "marks": [],
        }
        evs.insert(index, e)
        evs.sort(key=_event_order)
        self.edited.add(cid)
        self.fields[v["id"]].add("added")
        self._index()

    def _reserve(self, ids):
        if len(set(ids)) != len(ids) or set(ids) & (
            self.by_id.keys() | self.marks.keys() | all_ids(self.files["layout"]) | self.created
        ):
            raise ProjectError("An added id is already in use")
        self.created.update(ids)

    def _change_tremolo(self, cid, e, value):
        """Keep printed values. Joining two notes halves both elapsed durations. Removing
        the sign restores them. A replay whose anchors no longer fit is left unresolved."""
        events = self.cells[cid]["events"]
        strokes, partner = value["strokes"], value["partner"]
        pair = _partner(events, e)
        if e["kind"] != "note" or (e["grace"] and strokes):
            return False
        if pair:
            if partner != self.event_keys.get(pair["id"]) or not partner:
                return False
            group = [e, pair] if _tremolo(e) == "start" else [pair, e]
        elif partner:
            match = self.keys.get(partner)
            if not match or match[0] != cid or not strokes:
                return False
            other = match[1]
            voice = [x for x in events if x["voice"] == e["voice"]]
            index = voice.index(e)
            if (
                index + 1 >= len(voice)
                or voice[index + 1] is not other
                or other["kind"] != "note"
                or other["grace"]
                or other.get("tremolo")
                or e.get("tremolo")
                or Fraction(other["duration"]) != Fraction(e["duration"])
                or Fraction(other["onset"]) != Fraction(e["onset"]) + Fraction(e["duration"])
                or e.get("tuplet") != other.get("tuplet")
            ):
                return False
            group = [e, other]
        else:
            if _tremolo(e) in ("start", "stop") and strokes:
                return False  # an unmatched end can be cleared before adding new strokes
            group = [e]

        for index, item in enumerate(group):
            role = ("start", "stop")[index] if partner else "single"
            mark = dict(type=role, strokes=strokes) if strokes else None
            if item.get("tremolo") == mark:
                continue
            was_paired = _tremolo(item) in ("start", "stop")
            if was_paired != bool(strokes and partner) and not item["grace"]:
                old = Fraction(item["duration"])
                length = old * 2 if was_paired else old / 2
                _shift(events, events.index(item) + 1, item["voice"], length - old)
                item["duration"] = str(length)
                self.fields[item["id"]].add("duration")
            item["tremolo"] = mark
            _keep_order(item)
            self.fields[item["id"]].add("tremolo")
            self.edited.add(cid)
        events.sort(key=_event_order)
        return True

    def _apply(self, tx, i, op):
        kind, v = op["op"], op.get("value")
        if kind == "event.insert":
            return self._insert(tx, i, v)
        key = op["target"]
        found = self.keys.get(key)
        if kind == "note.add":
            self.locations["u:" + v["id"]] = self.locations.get(key)
        if not found or (kind.startswith("note.") and kind != "note.add" and not found[2]):
            return self._dormant(tx, i, key)
        cid, e, n = found
        evs = self.cells[cid]["events"]
        field = None
        if kind in ("note.position", "note.accidental"):
            attr = kind.split(".")[1]
            original = self.links.get(n["id"], {})
            if n.get(attr, original.get(attr)) == v:
                return
            # Restore the schema order even when an early file supplied only a head.
            position = n.pop("position", original.get("position"))
            accidental = n.pop("accidental", original.get("accidental"))
            head = n.pop("head", None)
            n.update(
                step=None,
                alter=None,
                octave=None,
                position=position,
                accidental=accidental,
                head=head,
            )
            n[attr] = v
            if n["position"] is None:
                raise ProjectError("This note has no readable staff position")
            e["notes"].sort(key=_note_key)
            field = "pitch" if attr == "position" else attr
            self.fields[n["id"]].add(field)
        elif kind == "note.add":
            if e["kind"] == "rest":
                raise ProjectError("A rest cannot take a chord tone")
            self._reserve([v["id"]])
            e["notes"].append(_note(v))
            e["notes"].sort(key=_note_key)
            field = "notes"
        elif kind == "note.delete":
            e["notes"].remove(n)
            kind = "event.delete" if not e["notes"] else kind
            field = "notes"
        elif kind == "event.rest":
            if e["kind"] == "rest":
                return
            e.update(kind="rest", notes=[])
            if e.get("tremolo"):
                if _tremolo(e) in ("start", "stop"):
                    e.update(type=None, dots=0)  # a rest takes the time of this one endpoint
                e.update(tremolo=None)
                _keep_order(e)
            field = "notes"
        elif kind == "event.tremolo":
            if not self._change_tremolo(cid, e, v):
                self.unresolved.append(
                    (
                        cid,
                        dict(
                            transaction=tx,
                            op=i,
                            text="Choose one note or two adjacent notes of equal length "
                            "in the same voice.",
                        ),
                    )
                )
            return
        elif kind == "event.fermata":
            marks = e.get("notations", [])
            if ("fermata" in marks) == v:
                return
            e["notations"] = [*marks, "fermata"] if v else [m for m in marks if m != "fermata"]
            _keep_order(e)
            field = "fermata"
        elif kind == "event.articulation":
            arts = e["articulations"]
            if (v["name"] in arts) == v["on"]:
                return
            if v["on"]:
                arts.append(v["name"])
            else:
                arts.remove(v["name"])
            field = "articulations"
        if kind == "event.delete":
            index = evs.index(e)
            if not e["grace"]:
                _shift(evs, index + 1, e["voice"], -Fraction(e["duration"]))
            evs.pop(index)
            evs.sort(key=_event_order)
            field = "duration"
        elif kind == "event.duration":
            # Each note of a two-note tremolo sounds half its written value, and both notes
            # are written with the same value: a new value applies to the pair.
            # A duration recorded by the beta had no partner and affected just one
            # event at full length. Preserve that meaning when replaying old journals.
            linked = "partner" in v
            if linked and (
                v["partner"] != partner_key(self, e["id"]) or _tremolo(e) not in ("start", "stop")
            ):
                return self._dormant(tx, i, key, cid)
            partner = _partner(evs, e) if linked else None
            changed = []
            for x in sorted([e, partner], key=evs.index) if partner else [e]:
                length = _duration(v, x.get("tuplet"))
                if linked:
                    length /= 2
                old = x.get("type"), x.get("dots", 0), Fraction(x["duration"])
                if old != (v["type"], v["dots"], length):
                    changed.append((x, length))
            if not changed:
                return
            for x, length in changed:
                if not x["grace"]:
                    _shift(evs, evs.index(x) + 1, x["voice"], length - Fraction(x["duration"]))
                x.update(type=v["type"], dots=v["dots"], duration=str(length))
                if x.get("whole_bars"):
                    x["whole_bars"] = None
                _keep_order(x)
                self.fields[x["id"]].add("duration")
            evs.sort(key=_event_order)
            field = "duration"
        self.fields[e["id"]].add(field)
        self.edited.add(cid)
        if kind in ("event.delete", "note.delete", "note.add", "event.rest"):
            self._index()
