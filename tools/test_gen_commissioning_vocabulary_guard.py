import copy
import importlib.util
import json
import tomllib
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
_MANIFEST = _ROOT / "shared/foci-firmware/src/commissioning/vocabulary.toml"
_BASELINE = _ROOT / "tools/vocabulary_baseline.json"


def _manifest():
    return tomllib.loads(_MANIFEST.read_text())


def test_manifest_matches_python_baseline():
    m, b = _manifest(), json.loads(_BASELINE.read_text())
    m_phase = {
        str(e["wire_code"]): {"label": e["label"], "trace_ident": e["trace_ident"]}
        for e in m["phase"]
    }
    assert m_phase == b["phase"], "manifest phase codes/labels differ from shipping host tables"
    m_break = {str(e["wire_code"]): e["label"] for e in m.get("breakaway", [])}
    assert m_break == b.get("breakaway", {}), "manifest breakaway differs from shipping host tables"
    m_action = {e["label"]: e["wire_code"] for e in m.get("action", [])}
    assert m_action == b.get("action", {}), "manifest action differs from shipping ACTION_CODES"


_g = importlib.util.spec_from_file_location(
    "genvocab", _ROOT / "tools/gen_commissioning_vocabulary.py"
)
genvocab = importlib.util.module_from_spec(_g)
_g.loader.exec_module(genvocab)


def _bad(mut):
    m = _manifest()
    mut(m)
    try:
        genvocab.validate(m)
    except genvocab.ManifestError:
        return
    raise AssertionError("validate accepted a malformed manifest")


def _has_group(group):
    return bool(_manifest().get(group))


def _reserved_phase_codes():
    return _manifest()["reserved"]["phase"]


def _pruned_manifest():
    """The current manifest reduced to the shape without the retired outer groups."""
    m = copy.deepcopy(_manifest())
    for group in genvocab.OPTIONAL_GROUPS:
        m.pop(group, None)
    m["reserved"] = copy.deepcopy(genvocab.RESERVED_SENTINEL_ONLY)
    return m


@pytest.mark.skipif(not _has_group("action"), reason="manifest has no action group")
def test_reserved_action_code_rejected():
    _bad(lambda m: m["action"].append({"ident": "X", "wire_code": 3, "label": "x", "doc": "d"}))


@pytest.mark.parametrize("code", _reserved_phase_codes())
def test_reserved_phase_code_rejected(code):
    _bad(
        lambda m: m["phase"].append(
            {"ident": "X", "wire_code": code, "label": "x", "trace_ident": "X", "doc": "d"}
        )
    )


def _replace_code(m, group, code, entry):
    m[group] = [e for e in m[group] if e["wire_code"] != code]
    m[group].append(entry)


@pytest.mark.skipif(not _has_group("action"), reason="manifest has no action group")
def test_retired_action_code_rejected():
    _bad(
        lambda m: _replace_code(
            m, "action", 1, {"ident": "X", "wire_code": 1, "label": "x", "doc": "d"}
        )
    )


@pytest.mark.skipif(not _has_group("workflow_shape"), reason="manifest has no workflow_shape group")
def test_retired_workflow_shape_code_rejected():
    _bad(
        lambda m: _replace_code(
            m,
            "workflow_shape",
            1,
            {"ident": "X", "wire_code": 1, "const_stem": "SHAPE_X", "doc": "d"},
        )
    )


@pytest.mark.skipif(20 not in _reserved_phase_codes(), reason="phase code 20 is not reserved")
def test_retired_phase_code_rejected():
    _bad(
        lambda m: _replace_code(
            m,
            "phase",
            20,
            {"ident": "X", "wire_code": 20, "label": "x", "trace_ident": "X", "doc": "d"},
        )
    )


def test_missing_reserved_table_rejected():
    _bad(lambda m: m.pop("reserved"))


def test_altered_reserved_values_rejected():
    _bad(lambda m: m["reserved"].__setitem__("phase", [0, 1]))


def test_pruned_manifest_accepted():
    genvocab.validate(_pruned_manifest())


def test_pruned_manifest_with_empty_groups_accepted():
    m = _pruned_manifest()
    for group in genvocab.OPTIONAL_GROUPS:
        m[group] = []
    genvocab.validate(m)


def test_pruned_manifest_requires_phase_group():
    m = _pruned_manifest()
    m["phase"] = []
    try:
        genvocab.validate(m)
    except genvocab.ManifestError:
        return
    raise AssertionError("validate accepted a manifest without phases")


def test_pruned_manifest_emits_phase_tables_only():
    m = _pruned_manifest()
    rust = genvocab.emit_rust(m)
    assert "pub enum CommissionPhase" in rust
    assert "AutotuneAction" not in rust
    assert "BreakawayPhase" not in rust
    assert "VelocityAutotuneWorkflowKind" not in rust
    assert rust.endswith("    ];\n}\n")
    klipper = genvocab.emit_klipper(m)
    assert klipper.count("PHASE_NAMES") == 1
    assert "ACTION_CODES" not in klipper
    assert "BREAKAWAY_PHASE_NAMES" not in klipper
    assert "SHAPE_" not in klipper
    assert "BREAKAWAY_PHASE_NAMES" not in genvocab.emit_trace(m)


def test_duplicate_wire_code_rejected():
    _bad(
        lambda m: m["phase"].append(
            {**m["phase"][0], "ident": "Dup", "trace_ident": "Dup"},
        )
    )


def test_duplicate_ident_rejected():
    _bad(
        lambda m: m["phase"].append(
            {**m["phase"][0], "wire_code": m["phase"][-1]["wire_code"] + 100}
        )
    )


def test_out_of_range_code_rejected():
    _bad(lambda m: m["phase"].__setitem__(0, {**m["phase"][0], "wire_code": 256}))


def test_keyword_ident_rejected():
    _bad(lambda m: m["phase"].__setitem__(0, {**m["phase"][0], "ident": "match"}))


def test_missing_required_field_rejected():
    _bad(
        lambda m: m["phase"].__setitem__(
            0, {k: v for k, v in m["phase"][0].items() if k != "trace_ident"}
        )
    )


def test_non_string_label_rejected():
    _bad(lambda m: m["phase"].__setitem__(0, {**m["phase"][0], "label": 5}))


def test_current_manifest_accepted():
    genvocab.validate(_manifest())


def test_generator_idempotent():
    m = genvocab.load()
    genvocab.validate(m)
    for path, emit in genvocab.TARGETS:
        assert path.read_text() == emit(m)


def test_check_mode_clean():
    assert genvocab.main(["--check"]) == 0
