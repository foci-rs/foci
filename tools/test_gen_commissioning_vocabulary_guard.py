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
    assert set(b) == {"phase", "error"}, "baseline must carry the phase and error tables"


def _error_rows(m):
    return {
        str(e["wire_code"]): {
            "ident": e["ident"],
            "retired": e["retired"],
            "reason": e["reason"],
            "trace_name": genvocab.error_trace_name(e),
            "phrase": e.get("phrase"),
            "hard_fault": e.get("hard_fault", False),
        }
        for e in m["error"]
    }


def test_error_manifest_matches_baseline():
    assert _error_rows(_manifest()) == json.loads(_BASELINE.read_text())["error"], (
        "error entries and the baseline must change together: a new code or a retirement "
        "needs a baseline edit in the same change"
    )


def test_baseline_has_no_reactivated_or_recoded_error():
    for code, row in json.loads(_BASELINE.read_text())["error"].items():
        entry = next((e for e in _manifest()["error"] if str(e["wire_code"]) == code), None)
        assert entry is not None, f"error code {code} was removed"
        assert entry["ident"] == row["ident"], f"error code {code} changed ident"
        assert not (row["retired"] and not entry["retired"]), f"error code {code} reactivated"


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


def test_emitted_outputs_carry_the_phase_and_error_tables():
    m = _manifest()
    rust = genvocab.emit_rust(m)
    assert "pub enum CommissionPhase" in rust
    assert "pub enum CommissionError" in rust
    assert rust.count("pub enum") == 2
    klipper, trace = genvocab.emit_klipper(m), genvocab.emit_trace(m)
    for emitted in (klipper, trace):
        assert emitted.count("PHASE_NAMES") == 1
    for table in ("COMMISSION_REASON_NAMES", "FAILURE_PHRASES", "HARD_FAULT_CODES"):
        assert klipper.count(table) == 1
    assert trace.count("COMMISSION_ERROR_NAMES") == 1


def test_retired_errors_are_never_emitted_to_rust_but_stay_in_host_tables():
    m = _manifest()
    rust = genvocab.emit_rust(m)
    retired = [e for e in m["error"] if e["retired"]]
    assert retired
    klipper, trace = genvocab.emit_klipper(m), genvocab.emit_trace(m)
    for e in retired:
        assert f"    {e['ident']},\n" not in rust
        assert f"Self::{e['ident']} =>" not in rust
        assert f"    {e['wire_code']}: {json.dumps(e['reason'])},\n" in klipper
        assert f"    {e['wire_code']}: {json.dumps(genvocab.error_trace_name(e))},\n" in trace


def test_error_doc_states_its_code_only_through_the_generator():
    m = _manifest()
    rust = genvocab.emit_rust(m)
    live = [e for e in m["error"] if not e["retired"]]
    assert rust.count("/// Code ") == len(live)
    for e in live:
        assert f"    /// Code {e['wire_code']}.\n    {e['ident']},\n" in rust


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


def _error(m, code):
    return next(e for e in m["error"] if e["wire_code"] == code)


def _bad_error(mut):
    def apply(m):
        mut(m["error"])

    _bad(apply)


def test_reserved_error_codes_rejected():
    for code in (0, 41):
        _bad_error(
            lambda errs, code=code: errs.append({**errs[0], "ident": "X", "wire_code": code})
        )


def test_altered_reserved_error_values_rejected():
    _bad(lambda m: m["reserved"].__setitem__("error", [0]))


def test_error_group_required():
    _bad(lambda m: m.__setitem__("error", []))


def test_duplicate_error_code_rejected():
    _bad_error(lambda errs: errs.append({**errs[0], "ident": "Dup"}))


def test_duplicate_error_ident_rejected():
    _bad_error(lambda errs: errs.append({**errs[0], "wire_code": 200}))


def test_out_of_order_error_rejected():
    _bad_error(lambda errs: errs.insert(0, errs.pop()))


def test_error_unknown_key_rejected():
    _bad_error(lambda errs: errs[0].__setitem__("extra", "x"))


def test_error_missing_required_field_rejected():
    for field in ("ident", "wire_code", "doc", "reason", "retired"):
        _bad_error(lambda errs, field=field: errs[0].pop(field))


def test_error_non_boolean_flags_rejected():
    for field in ("retired", "hard_fault"):
        for bad in ("true", 1):
            _bad_error(lambda errs, field=field, bad=bad: errs[0].__setitem__(field, bad))


def test_error_non_string_fields_rejected():
    for field in ("ident", "doc", "reason", "trace_name", "phrase"):
        _bad_error(lambda errs, field=field: errs[0].__setitem__(field, 5))


def test_error_doc_stating_a_code_rejected():
    _bad_error(lambda errs: errs[0].__setitem__("doc", "Motor enabled. Code 1."))


def test_error_keyword_ident_rejected():
    for ident in ("match", "gen", "_"):
        _bad_error(lambda errs, ident=ident: errs[0].__setitem__("ident", ident))


def test_error_code_range_rejected():
    _bad_error(lambda errs: errs.append({**errs[0], "ident": "Big", "wire_code": 256}))


def test_baseline_guard_catches_a_reactivated_error():
    m = _manifest()
    next(e for e in m["error"] if e["retired"])["retired"] = False
    assert _error_rows(m) != json.loads(_BASELINE.read_text())["error"]


def test_baseline_guard_catches_an_unrecorded_new_error():
    m = _manifest()
    m["error"].append(
        {
            "ident": "Brand",
            "wire_code": 200,
            "doc": "New.",
            "reason": "new",
            "retired": False,
        }
    )
    assert _error_rows(m) != json.loads(_BASELINE.read_text())["error"]
