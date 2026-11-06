import importlib.util
import json
import tomllib
from pathlib import Path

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
    assert set(b) == {"phase"}, "baseline must carry the phase table only"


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


def test_reserved_phase_code_rejected():
    _bad(
        lambda m: m["phase"].append(
            {"ident": "X", "wire_code": 0, "label": "x", "trace_ident": "X", "doc": "d"}
        )
    )


def test_missing_reserved_table_rejected():
    _bad(lambda m: m.pop("reserved"))


def test_altered_reserved_values_rejected():
    _bad(lambda m: m["reserved"].__setitem__("phase", [0, 1]))


def test_phase_group_required():
    _bad(lambda m: m.__setitem__("phase", []))


def test_removed_outer_groups_rejected_as_reserved_shape():
    _bad(lambda m: m["reserved"].__setitem__("action", [0]))


def test_emitted_outputs_carry_only_the_phase_tables():
    m = _manifest()
    rust = genvocab.emit_rust(m)
    assert "pub enum CommissionPhase" in rust
    assert rust.count("pub enum") == 1
    for emitted in (genvocab.emit_klipper(m), genvocab.emit_trace(m)):
        assert emitted.count("PHASE_NAMES") == 1


def test_generator_never_targets_the_frozen_legacy_vocabulary():
    legacy = _ROOT / "host/foci-trace/foci_trace/_legacy_vocabulary.py"
    assert legacy.is_file()
    assert legacy not in {path for path, _ in genvocab.TARGETS}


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
