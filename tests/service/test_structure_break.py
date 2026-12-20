"""structure.break through the editor: one journal transaction per choice, undo and redo,
the choice kept across a restart, and a choice the bars contradict refused with its reason."""

import json

import pytest
from test_editor import PID, _get, _save, _step, _xml
from test_editor_support import editor_packages  # noqa: F401

from scorista import formats
from scorista.edits import score as engine

pytestmark = pytest.mark.usefixtures("editor_packages")


def brk(staff, value, page=PID):
    return dict(op="structure.break", target={"page": page, "staff": staff}, value=value)


def _prediction(root):
    """The trio as a page reader leaves it: no bar indices, so the systems order the bars."""
    page = root / "pages" / PID
    layout = formats.load(page / "layout.json")
    for cell in layout["cells"]:
        cell["bar"]["index"] = None
    formats.dump(layout, page / "layout.json")
    assert formats.validate_page_set(page) == []


def _systems(client):
    view = _get(client, "/editor/structure")
    return [[r["staff_id"] for r in s["staves"]] for s in view["systems"]], view["breaks"]


def _refused(client, ops):
    body = dict(request="refused", base_revision=0, label="Systems", ops=ops)
    status, error = client.json("POST", "/editor/commands", body)
    assert status == 400, error
    doc = _get(client, "/editor/document")
    assert doc["revision"] == 0 and doc["undo"] is None  # the journal did not take it
    return error["error"]


def test_latest_choice_per_staff_wins_under_both_settings():
    log = dict(
        settings={"instrument_rows": "auto"},
        transactions=[
            dict(ops=[brk("st3", False)]),
            dict(ops=[brk("st5", True), brk("st3", True)]),
            dict(ops=[brk("st6", False, page="0009")]),  # a page the document no longer has
        ],
    )
    latest = [dict(page=0, staff="st5", value=True), dict(page=0, staff="st3", value=True)]
    expected = {"breaks": latest}
    assert engine.overrides([PID], None, log) == expected
    log["settings"] = {"instrument_rows": "ask"}
    assert engine.overrides([PID], None, log) == expected
    assert engine.overrides([PID], None, dict(log, transactions=[])) == {}


def test_new_system_is_one_transaction_with_undo_redo_and_restart(served):
    from scorista.service.app import Service
    from scorista.service.project import Project

    c, root = served()
    _prediction(root)
    before = _xml(c)
    assert len(_get(c, "/editor/document")["bars"]) == 6
    assert _systems(c) == ([["st1", "st2", "st3"], ["st4", "st5", "st6"]], [])
    result = _save(c, 0, [brk("st2", True)])
    assert (result["transaction"], result["pages"]) == ("t1", [PID])
    split = _xml(c)
    doc = _get(c, "/editor/document")
    assert len(doc["bars"]) == 9
    places = [(cell["part"], cell["staff"], cell["bar"]) for cell in doc["cells"]]
    assert len(places) == len(set(places)) == 18  # no bar lost or doubled
    choice = dict(page=PID, staff="st2", value=True, applied=True, reason=None)
    assert _systems(c) == ([["st1"], ["st2", "st3"], ["st4", "st5", "st6"]], [choice])
    stored = json.loads((root / "corrections.json").read_text())
    assert stored["version"] == 2
    assert stored["transactions"][-1]["ops"] == [brk("st2", True)]
    _step(c, "undo", 1)
    assert _xml(c) == before and len(_get(c, "/editor/document")["bars"]) == 6
    assert _systems(c)[1] == []
    _step(c, "redo", 2)
    assert _xml(c) == split
    assert _save(c, 3, [brk("st2", True)])["transaction"] is None  # already so
    c.service.project.close()
    project = Project(root)
    try:
        reopened = Service(project, None)
        assert len(reopened.editor_document()["bars"]) == 9
    finally:
        project.close()


@pytest.mark.parametrize(
    ("prediction", "ops", "words"),
    [
        (True, [brk("st1", False)], "No system stands above this staff on the page."),
        (True, [brk("st4", False)], "do not line up with those of the system above"),
        (False, [brk("st2", True)], "numbered as the same bars as the staves above"),
        (False, [brk("st4", False)], "numbered as other bars than the system above"),
        (True, [brk("st2", True), brk("st4", False)], "do not line up"),
    ],
    ids=["first-staff", "other-barlines", "numbered-split", "numbered-join", "whole-command"],
)
def test_a_choice_the_bars_contradict_is_refused(served, prediction, ops, words):
    c, root = served()
    if prediction:
        _prediction(root)
    before = _xml(c)
    message = _refused(c, ops)
    assert message.startswith("This system change cannot be made.") and words in message
    assert _xml(c) == before


def test_unknown_staff_and_invalid_value_are_refused(served):
    c, _ = served()
    assert _refused(c, [brk("nope", True)]) == "Unknown staff or cell"
    assert _refused(c, [dict(brk("st2", True), value="yes")]) == "Invalid editor request"
    assert _refused(c, [dict(brk("st2", True), page=PID)]) == "Invalid editor request"


def test_split_keeps_the_cursor_and_original_anchored_to_the_same_printed_cell(served):
    c, root = served()
    _prediction(root)
    doc = _get(c, "/editor/document")
    chosen = next(cell for cell in doc["cells"] if cell["staff_id"] == "st2")
    part, index = chosen["part"], chosen["bar"]
    cursor = dict(part=part, bar=index, order="system")
    assert c.json("PUT", "/editor/cursor", cursor) == (200, {})
    original = c.service.editor_bar(part, index, 0)
    _save(c, 0, [brk("st2", True)])
    changed = _get(c, "/editor/document")
    moved = next(cell for cell in changed["cells"] if cell["cell"] == chosen["cell"])
    assert moved["bar"] != chosen["bar"]
    assert changed["cursor"] == dict(part=moved["part"], bar=moved["bar"], order="system")
    assert all(
        cell["edited"] for cell in changed["cells"] if cell["staff_id"] in {"st1", "st2", "st3"}
    )
    source = c.service.editor_bar(moved["part"], moved["bar"], 0, True)
    assert source["cells"] == original["cells"]
    assert source["voices"] == original["voices"]
    assert source["musicxml"] == original["musicxml"]
    _save(c, 1, [brk("st2", False)])
    restored = _get(c, "/editor/document")
    assert restored["cursor"] == cursor
    assert not any(c["edited"] for c in restored["cells"])
