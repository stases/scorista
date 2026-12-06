"""Check whether other staves place a printed note column on a different beat."""

from collections import Counter, defaultdict

from scorista.formats.geometry import LayoutIndex

ONSET_SPACE = 0.6  # maximum horizontal separation of heads, in staff spaces


def staff_onsets(layout, events, marks):
    """Two other single-voice staves agree on a different onset at the same x.
    Use the supplied events, including edits. A staff votes once per printed column.
    A chord contributes its lowest head. An isolated disagreement flags only its cell.
    """
    idx = LayoutIndex(layout)
    entries = {entry["cell"]: entry for entry in events["cells"]}
    columns = defaultdict(dict)
    for c in layout["cells"]:
        entry = entries.get(c["id"], {})
        notes = [e for e in entry.get("events", []) if not e["grace"] and e["notes"]]
        anchors = []
        if len({e["voice"] for e in notes}) == 1:
            for e in notes:
                head = marks.get(e["notes"][0].get("head"))
                if head and head["cell"] == c["id"]:
                    x0, _, x1, _ = head["box"]
                    anchors.append(((x0 + x1) / 2, e["onset"], head["id"]))
        key = (idx.staff_system[c["staff"]], c["left"], c["right"])
        columns[key][c["id"]] = anchors

    out = []
    for col in columns.values():
        if len(col) < 3:
            continue
        for cid, notes in col.items():
            near = ONSET_SPACE * idx.staves[idx.cells[cid]["staff"]]["staff_space"]
            for x, onset, head in notes:
                votes = Counter()
                for other, peers in col.items():
                    if other != cid:
                        beats = {t for px, t, _ in peers if abs(px - x) <= near}
                        if len(beats) == 1:
                            votes.update(beats)
                leaders = votes.most_common(2)
                if (
                    onset not in votes
                    and leaders
                    and leaders[0][1] >= 2
                    and (len(leaders) == 1 or leaders[0][1] > leaders[1][1])
                ):
                    beat = leaders[0][0]
                    out.append(
                        dict(
                            cell=cid,
                            kind="staff_onset",
                            marks=[head],
                            text=f"This note starts at {onset}. Other staves read "
                            f"{beat} at the same printed position.",
                        )
                    )
                    break

    return out
