from copy import deepcopy

import pytest

from scorista.edits.operations import stored_op, validate
from scorista.service.project import ProjectError


@pytest.mark.parametrize(
    "op",
    [
        {"op": "unknown"},
        {"op": "note.position", "page": "../a", "target": "h:m", "value": 2},
        {"op": "note.position", "page": "0001", "target": "h:m", "value": True},
        {"op": "note.delete", "page": "0001", "target": "r:m"},
        {"op": "note.accidental", "page": "0001", "target": "h:m", "value": "F#"},
        {
            "op": "event.duration",
            "page": "0001",
            "target": "h:m",
            "value": {"type": "x", "dots": 1},
        },
        {"op": "review.set", "target": {"page": "0001", "cell": "c1"}, "value": {"checked": True}},
        {
            "op": "score.change",
            "target": {"page": "0001", "cell": "c1"},
            "value": {"kind": "time", "value": {"beats": 3, "beat_type": 0}, "through": "next"},
        },
        {
            "op": "part.name",
            "target": {"page": "0001", "staff": "st1"},
            "value": "X",
            "extra": False,
        },
    ],
)
def test_reject_invalid_wire_operations(op):
    with pytest.raises(ProjectError) as error:
        validate("commands", dict(request="r", base_revision=0, label="Edit", ops=[op]))
    assert error.value.status == 400


def test_unordered_wire_objects():
    op = dict(value=dict(beat_type=8, beats=3), kind="time", through="next")
    body = dict(
        ops=[dict(value=op, target=dict(cell="c1", page="0001"), op="score.change")],
        label="Time",
        request="r",
        base_revision=0,
    )
    original = deepcopy(body)
    validate("commands", body)
    persisted = stored_op(body["ops"][0])
    assert list(persisted) == ["op", "target", "value"]
    assert list(persisted["target"]) == ["page", "cell"]
    assert list(persisted["value"]) == ["kind", "value", "through"]
    assert list(persisted["value"]["value"]) == ["beats", "beat_type"]
    assert body == original


def test_whole_bar_is_optional_and_only_applies_to_rests():
    value = dict(
        id="u00000001",
        cell="c1",
        voice=1,
        before=None,
        kind="rest",
        type="eighth",
        dots=0,
        notes=[],
    )
    op = dict(op="event.insert", page="0001", value=value)
    body = dict(request="r", base_revision=0, label="Insert", ops=[op])
    validate("commands", body)
    assert "whole_bar" not in stored_op(op)["value"]
    for enabled in (False, True):
        value["whole_bar"] = enabled
        validate("commands", body)
        assert stored_op(op)["value"]["whole_bar"] is enabled
    value.update(kind="note", notes=[dict(id="u00000002", position=0, accidental=None)])
    with pytest.raises(ProjectError, match="Only a rest"):
        validate("commands", body)
    value["whole_bar"] = None
    with pytest.raises(ProjectError, match="Invalid editor request"):
        validate("commands", body)
