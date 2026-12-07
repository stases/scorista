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


def _shift(events, first, voice, delta):
    for e in events[first:]:
        if e["voice"] == voice:
            e["onset"] = str(max(0, Fraction(e["onset"]) + delta))


def _event_order(e):
    return Fraction(e["onset"]), e["voice"], not e["grace"]


class Reading:
    def __init__(self, base, ops, assembly, ink):
        self.files = dict(base)
        self.model_marks = {m["id"] for m in base["symbols"]["marks"]}
        layout, symbols = base["layout"], base["symbols"]
        self.edited = set()
        self.fields = defaultdict(set)
        self.unresolved = []
        self.locations = {}
        self.aliases = {}
        self.links = {}
        self.legacy_signs = {}
        self.created = set()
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
        self.locations.update(
            {
                prefix + m["id"]: m["cell"]
                for m in base["symbols"]["marks"]
                for prefix in ("h:", "r:")
            }
        )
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
        event_ops = [
            (t, i, o)
            for t, i, o in ops
            if o["op"].startswith(("note.", "event.")) and o["op"] != "note.tie"
        ]
        self.events = deepcopy(events) if event_ops else events
        self.cells = {c["cell"]: c for c in self.events["cells"]}
        self._index()
        # A made-rest event remains selectable by its original ink.
        self.aliases = dict(self.event_keys)
        for tx, i, op in event_ops:
            self._apply(tx, i, op)
        for tx, i, op in ops:
            if op["op"] == "note.tie":
                found = self.keys.get(op["target"])
                if found and found[2]:
                    self.edited.add(found[0])
                    self.fields[found[2]["id"]].add("tie")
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
        length = _duration(v)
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
            "type": v["type"],
            "dots": v["dots"],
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
            field = "notes"
        elif kind == "event.articulation":
            arts = e["articulations"]
            if (v["name"] in arts) == v["on"]:
                return
            if v["on"]:
                arts.append(v["name"])
            else:
                arts.remove(v["name"])
            field = "articulations"
        if kind in ("event.duration", "event.delete"):
            index = evs.index(e)
            old_length = Fraction(e["duration"])
            length = _duration(v, e.get("tuplet")) if kind == "event.duration" else 0
            if not e["grace"]:
                _shift(evs, index + 1, e["voice"], length - old_length)
            if kind == "event.delete":
                evs.pop(index)
            else:
                if (e.get("type"), e.get("dots", 0), old_length) == (v["type"], v["dots"], length):
                    return
                e.update(type=v["type"], dots=v["dots"], duration=str(length))
                if e.get("whole_bars"):
                    e["whole_bars"] = None
                e.update({k: e.pop(k) for k in READ_FIELDS if k in e})
            evs.sort(key=_event_order)
            field = "duration"
        self.fields[e["id"]].add(field)
        self.edited.add(cid)
        if kind in ("event.delete", "note.delete", "note.add", "event.rest"):
            self._index()
