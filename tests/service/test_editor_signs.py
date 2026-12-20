"""Direct correction of musical signs on a copy of the pre-editor trio fixture."""

from xml.etree import ElementTree

import pytest
from test_editor import PID, _get, _replayed, _save, _step, _validate_effective, _xml
from test_editor_support import editor_packages  # noqa: F401

pytestmark = pytest.mark.usefixtures("editor_packages")


def _bar(c, index=2):
    return _get(c, f"/editor/bar?part=P1&bar={index}&context=0")


def _rows(c):
    return _bar(c)["voices"][0]["events"]


def _attacks(c):
    # The last event of this bar is a chord. Count its two simultaneous pitches once.
    return len({note["start"] for note in c.service.editor_play("P1", 2, 2)["notes"]})


def _tremolo(key, partner, strokes=2):
    return dict(
        op="event.tremolo", page=PID, target=key, value=dict(strokes=strokes, partner=partner)
    )


def test_edit_pair_from_either_end_and_remove_it(served):
    c, root = served()
    a, b, d = [e["key"] for e in _rows(c)]
    assert _bar(c)["total"] == "3/4"
    _save(c, 0, [_tremolo(a, b)])
    first, second, last = _rows(c)
    assert first["tremolo"] == dict(type="start", strokes=2, partner=b)
    assert second["tremolo"] == dict(type="stop", strokes=2, partner=a)
    assert first["duration"] == second["duration"] == "1/8"
    assert first["type"] == second["type"] == "quarter"
    assert last["key"] == d and last["onset"] == "1/4"
    assert _attacks(c) == 5
    _validate_effective(root)
    _save(c, 1, [_tremolo(b, a, 3)])
    assert [r["tremolo"]["strokes"] for r in _rows(c)[:2]] == [3, 3]
    assert _attacks(c) == 9
    _save(
        c,
        2,
        [dict(op="event.duration", page=PID, target=b, value=dict(type="half", dots=0, partner=a))],
    )
    assert _bar(c)["total"] == "3/4"
    assert [e["type"] for e in _rows(c)] == ["half", "half", "quarter"]
    assert _rows(c)[2]["onset"] == "1/2"
    paired = _xml(c)
    assert len(ElementTree.fromstring(paired).findall(".//tremolo")) == 2
    _save(c, 3, [_tremolo(b, a, 0)])
    assert all(not e["tremolo"] for e in _rows(c))
    assert _bar(c)["total"] == "5/4"
    assert not ElementTree.fromstring(_xml(c)).findall(".//tremolo")
    _validate_effective(root)
    _replayed(c.service)
    _step(c, "undo", 4)
    assert _xml(c) == paired


@pytest.mark.parametrize("op", ["event.rest", "event.delete"])
def test_a_broken_pair_is_flagged_locally_and_never_plays_or_exports_orphan_strokes(served, op):
    c, root = served()
    a, b, _ = [e["key"] for e in _rows(c)]
    _save(c, 0, [_tremolo(a, b)])
    _save(c, 1, [dict(op=op, page=PID, target=b)])
    assert [r["kind"] for r in _bar(c)["reasons"]].count("tremolo") == 1
    assert not any(r["kind"] == "tremolo" for r in _bar(c, 0)["reasons"])
    assert not ElementTree.fromstring(_xml(c)).findall(".//tremolo")
    assert _attacks(c) == 2
    _validate_effective(root)
    _save(c, 2, [_tremolo(a, None, 0)])
    assert not any(r["kind"] == "tremolo" for r in _bar(c)["reasons"])


def test_refuse_non_adjacent_and_unequal_pairs_without_saving(served):
    c, _ = served()
    a, _, d = [e["key"] for e in _rows(c)]
    first, second = [e["key"] for e in _bar(c, 0)["voices"][0]["events"][:2]]
    for op in [_tremolo(a, d), _tremolo(first, second), _tremolo(a, a), _tremolo(a, None, 9)]:
        body = dict(request="bad-pair", base_revision=0, label="Tremolo", ops=[op])
        assert c.json("POST", "/editor/commands", body)[0] == 400
        assert _bar(c)["revision"] == 0


def test_a_fermata_on_a_rest_reopens_the_check_without_delaying_other_staves(served):
    c, root = served()
    bar = _bar(c, 1)
    rest = bar["voices"][0]["events"][-1]
    assert rest["kind"] == "rest"
    target = dict(page=PID, cell=bar["cells"][0]["cell"])
    _save(c, 0, [dict(op="review.set", target=target, value=dict(layer="notes", checked=True))])
    before = c.service.editor_play("all", 0, 3)
    _save(c, 1, [dict(op="event.fermata", page=PID, target=rest["key"], value=True)])
    bar = _bar(c, 1)
    assert bar["review"] == dict(checked=False, expired=True)
    assert bar["voices"][0]["events"][-1]["fermata"]
    assert c.service.editor_play("all", 0, 3) == before
    assert ElementTree.fromstring(_xml(c)).find(".//note[rest]/notations/fermata") is not None
    _validate_effective(root)
    _step(c, "undo", 2)
    assert _bar(c, 1)["review"]["checked"]


def test_history_version_changes_only_when_new_edits_need_it_including_redo(served):
    from scorista.edits.operations import validate_log
    from scorista.service.app import Service
    from scorista.service.project import Project, ProjectError

    c, root = served()
    key = _rows(c)[0]["key"]
    position = dict(op="note.position", page=PID, target=key, value=9)
    _save(c, 0, [position])
    assert c.service.project.corrections()["version"] == 1
    before = _xml(c)
    _save(c, 1, [dict(op="event.fermata", page=PID, target=key, value=True)])
    changed = _xml(c)
    assert before != changed
    assert c.service.project.corrections()["version"] == 2
    _step(c, "undo", 2)
    assert _xml(c) == before
    history = c.service.project.corrections()
    assert history["version"] == 2 and history["undone"]
    with pytest.raises(ProjectError, match="version 2"):
        validate_log(history | {"version": 1})
    c.service.project.close()
    project = Project(root)
    try:
        reopened = Service(project, None)
        assert reopened.musicxml().encode() == before
        reopened.editor_write("redo", dict(request="redo3", base_revision=3))
        assert reopened.musicxml().encode() == changed
        reopened.editor_write("undo", dict(request="undo4", base_revision=4))
        assert reopened.musicxml().encode() == before
        # A fresh v1 edit replaces the v2 redo chain.
        reopened.editor_write(
            "commands",
            dict(request="another", base_revision=5, label="Pitch", ops=[position | {"value": 8}]),
        )
        history = project.corrections()
        assert history["version"] == 1 and not history["undone"]
        validate_log(history)
    finally:
        project.close()
