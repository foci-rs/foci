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
    assert set(b) == {"phase", "error", "level", "subsystem", "event", "operation", "detail"}, (
        "baseline must carry the phase, error, level, subsystem, event, operation and detail tables"
    )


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


def test_generator_idempotent_trace_host_rust():
    """The trace host Rust vocabulary is generated only when the directory exists."""
    m = genvocab.load()
    genvocab.validate(m)
    if genvocab.TRACE_HOST_RUST_OUT.parent.is_dir():
        assert genvocab.TRACE_HOST_RUST_OUT.read_text() == genvocab.emit_trace_host_rust(m)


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


_TRACE_GROUPS = ("level", "subsystem", "event", "operation")


def _trace_rows(m):
    rows = {}
    for group in _TRACE_GROUPS:
        rows[group] = {}
        for e in m[group]:
            row = {"ident": e["ident"]}
            if "retired" in e:
                row["retired"] = e["retired"]
            if "subsystem" in e:
                row["subsystem"] = e["subsystem"]
            rows[group][str(e["wire_code"])] = row
    return rows


def _baseline_trace_rows():
    b = json.loads(_BASELINE.read_text())
    return {group: b[group] for group in _TRACE_GROUPS}


def test_trace_manifest_matches_baseline():
    assert _trace_rows(_manifest()) == _baseline_trace_rows(), (
        "level, subsystem, event and operation entries and the baseline must change together: "
        "a new code or a retirement needs a baseline edit in the same change"
    )


def test_baseline_has_no_removed_recoded_or_reactivated_trace_code():
    m = _manifest()
    for group, rows in _baseline_trace_rows().items():
        for code, row in rows.items():
            entry = next((e for e in m[group] if str(e["wire_code"]) == code), None)
            assert entry is not None, f"{group} code {code} was removed"
            assert entry["ident"] == row["ident"], f"{group} code {code} changed ident"
            assert entry.get("subsystem") == row.get("subsystem"), f"{group} {code} moved"
            assert not (row.get("retired") and not entry["retired"]), f"{group} {code} reactivated"


def test_baseline_guard_catches_a_reactivated_trace_entry():
    for group in ("subsystem", "operation"):
        m = _manifest()
        next(e for e in m[group] if e["retired"])["retired"] = False
        assert _trace_rows(m) != _baseline_trace_rows()


def test_baseline_guard_catches_a_recoded_and_an_unrecorded_trace_entry():
    m = _manifest()
    m["event"][0]["ident"] = "Renamed"
    assert _trace_rows(m) != _baseline_trace_rows()
    m = _manifest()
    m["level"].append({"ident": "Debug", "wire_code": 4, "doc": "New."})
    assert _trace_rows(m) != _baseline_trace_rows()


def _bad_trace(group, mut):
    def apply(m):
        mut(m[group])

    _bad(apply)


def test_zero_and_reserved_trace_codes_rejected():
    for group in ("level", "subsystem", "operation"):
        _bad_trace(group, lambda es: es.insert(0, {**es[0], "ident": "Zero", "wire_code": 0}))
    for code in (110, 150, 164, 200):
        _bad_trace(
            "event",
            lambda es, code=code: es.append({**es[-1], "ident": "Late", "wire_code": code}),
        )


def test_event_code_just_outside_the_reserved_ranges_accepted():
    for code in (109, 165, 199, 201):
        m = _manifest()
        m["event"] = [e for e in m["event"] if e["wire_code"] < 100]
        m["event"].append({**m["event"][-1], "ident": "Edge", "wire_code": code})
        genvocab.validate(m)


def test_duplicate_trace_code_or_ident_rejected():
    for group in _TRACE_GROUPS:
        _bad_trace(group, lambda es: es.append({**es[-1], "ident": "Other"}))
        _bad_trace(
            group,
            lambda es: es.append({**es[-1], "wire_code": es[-1]["wire_code"] + 1}),
        )


def test_out_of_order_trace_entry_rejected():
    for group in _TRACE_GROUPS:
        _bad_trace(group, lambda es: es.reverse())


def test_trace_entry_shape_rejected():
    _bad_trace("level", lambda es: es[0].update(retired=False))
    for group in ("subsystem", "event", "operation"):
        _bad_trace(group, lambda es: es[0].pop("retired"))
        _bad_trace(group, lambda es: es[0].update(extra="x"))
    _bad_trace("event", lambda es: es[0].pop("subsystem"))


def test_trace_field_types_rejected():
    for group in ("subsystem", "event", "operation"):
        _bad_trace(group, lambda es: es[0].update(retired="no"))
    for group in _TRACE_GROUPS:
        _bad_trace(group, lambda es: es[0].update(wire_code=True))
        _bad_trace(group, lambda es: es[0].update(doc=""))
        _bad_trace(group, lambda es: es[0].update(ident=7))


def test_trace_code_ranges_enforced_per_group():
    for group in ("level", "subsystem", "operation"):
        _bad_trace(group, lambda es: es.append({**es[-1], "ident": "Big", "wire_code": 256}))
    _bad_trace("event", lambda es: es.append({**es[-1], "ident": "Big", "wire_code": 65536}))
    m = _manifest()
    m["event"].append({**m["event"][-1], "ident": "Wide", "wire_code": 300})
    genvocab.validate(m)


def test_trace_ident_must_be_pascal_case_words():
    for bad in ("info", "TMCControl", "Info_x", "2Info", "Info Two"):
        _bad_trace("level", lambda es, bad=bad: es[0].update(ident=bad))


def test_trace_ident_cannot_be_a_rust_keyword():
    _bad_trace("level", lambda es: es[0].update(ident="Self"))


def test_constant_names_cannot_collide_across_groups_that_share_a_module():
    _bad_trace(
        "event",
        lambda es: es.insert(
            0,
            {
                "ident": "LevelInfo",
                "wire_code": 10,
                "subsystem": "TmcControl",
                "doc": "Collides with the Info level constant.",
                "retired": False,
            },
        ),
    )


def test_event_subsystem_must_exist_and_be_live():
    _bad_trace("event", lambda es: es[0].update(subsystem="NoSuch"))
    _bad_trace("event", lambda es: es[0].update(subsystem="Klipper"))


def test_missing_trace_group_rejected():
    for group in _TRACE_GROUPS:
        _bad(lambda m, group=group: m.pop(group))


def test_altered_reserved_trace_values_rejected():
    _bad(lambda m: m["reserved"].update(event_ranges=[[110, 164]]))
    _bad(lambda m: m["reserved"].update(level=[]))
    _bad(lambda m: m["reserved"].pop("operation"))


# Constant and host names the hand-written source used before generation; derivation from the
# identifier must reproduce every one of them.
_RUST_NAMES = {
    "level": ["EVENT_LEVEL_INFO", "EVENT_LEVEL_WARN", "EVENT_LEVEL_ERROR"],
    "subsystem": [
        "SUBSYSTEM_TMC_CONTROL",
        "SUBSYSTEM_STEP_TIMER",
        "SUBSYSTEM_USB_TRACE",
        "SUBSYSTEM_KLIPPER",
        "SUBSYSTEM_HOMING_ENDSTOP",
        "SUBSYSTEM_SAFETY_SHUTDOWN",
        "SUBSYSTEM_COMMISSIONING",
    ],
    "event": [
        "EVENT_SPI_SAMPLE_DURATION",
        "EVENT_PHASE_BOUNDARY",
        "EVENT_COMMISSION_ENGINE_START",
        "EVENT_COMMISSION_PHASE_START",
        "EVENT_COMMISSION_PHASE_END",
        "EVENT_COMMISSION_ENGINE_TERMINAL",
    ],
    "operation": [
        "QUEUE_STEP",
        "SET_NEXT_STEP_DIR",
        "RESET_STEP_CLOCK",
        "TMC_CONTROL",
        "STEPPER_STOP",
        "STEPPER_LOOKUP",
        "STEP_TIMER_COMPARE",
        "STEP_QUEUE_DEPTH",
    ],
}


def test_derived_names_reproduce_the_hand_written_names():
    m = _manifest()
    for group, names in _RUST_NAMES.items():
        assert [genvocab.rust_const_name(group, e) for e in m[group]] == names
    assert [genvocab.trace_ident_name(e) for e in m["subsystem"]] == [
        "tmc_control",
        "step_timer",
        "usb_trace",
        "klipper",
        "homing_endstop",
        "safety_shutdown",
        "commissioning",
    ]
    assert [genvocab.trace_ident_name(e) for e in m["level"]] == ["info", "warn", "error"]
    assert [genvocab.trace_ident_name(e) for e in m["event"]][2:] == [
        "commission_engine_start",
        "commission_phase_start",
        "commission_phase_end",
        "commission_engine_terminal",
    ]


def test_retired_trace_codes_are_not_emitted_to_rust_but_stay_named_for_the_host():
    m = _manifest()
    trace_rust = genvocab.emit_trace_rust(m)
    operation_rust = genvocab.emit_operation_rust(m)
    python = genvocab.emit_trace(m)
    for name in ("SUBSYSTEM_KLIPPER", "SUBSYSTEM_HOMING_ENDSTOP"):
        assert f"const {name}" not in trace_rust
    for name in ("RESET_STEP_CLOCK", "STEPPER_STOP"):
        assert f"const {name}" not in operation_rust
    assert "4 (Klipper), 5 (HomingEndstop)" in trace_rust
    assert "3 (ResetStepClock), 5 (StepperStop)" in operation_rust
    assert '    4: "klipper",' in python and '    5: "homing_endstop",' in python
    assert "SUBSYSTEM_KLIPPER" not in python


def test_trace_outputs_carry_levels_constants_and_the_retired_event_ranges():
    m = _manifest()
    trace_rust = genvocab.emit_trace_rust(m)
    assert "#[repr(u8)]" in trace_rust
    assert trace_rust.index("Info = 1,") < trace_rust.index("Warn = 2,")
    assert trace_rust.index("Warn = 2,") < trace_rust.index("Error = 3,")
    assert "pub const EVENT_LEVEL_WARN: u8 = 2;" in trace_rust
    assert "pub const EVENT_COMMISSION_ENGINE_TERMINAL: u16 = 103;" in trace_rust
    assert "Event ids 110 through 164 and 200 are retired" in trace_rust
    python = genvocab.emit_trace(m)
    assert "SUBSYSTEM_COMMISSIONING = 7" in python
    assert "EVENT_PHASE_BOUNDARY = 12" in python
    assert '    103: "commission_engine_terminal",' in python
    assert '    3: "usb_trace",' in python and '    6: "safety_shutdown",' in python


def _detail_rows(m):
    return {
        f"{e['phase']}:{e['wire_code']}": {
            "ident": e["ident"],
            "retired": e["retired"],
            "label": e["label"],
        }
        for e in m["detail"]
    }


def test_detail_manifest_matches_baseline():
    assert _detail_rows(_manifest()) == json.loads(_BASELINE.read_text())["detail"], (
        "detail entries and the baseline must change together: a new code or a retirement "
        "needs a baseline edit in the same change"
    )


def test_baseline_has_no_reactivated_or_recoded_detail():
    rows = _detail_rows(_manifest())
    for key, row in json.loads(_BASELINE.read_text())["detail"].items():
        assert key in rows, f"detail {key} was removed"
        assert rows[key]["ident"] == row["ident"], f"detail {key} changed ident"
        assert not (row["retired"] and not rows[key]["retired"]), f"detail {key} reactivated"


def _bad_detail(mut):
    def apply(m):
        mut(m["detail"])

    _bad(apply)


def _live_detail(details):
    return next(e for e in details if not e["retired"])


def test_detail_group_required():
    _bad(lambda m: m.__setitem__("detail", []))


def test_detail_code_shared_within_a_phase_rejected():
    def mut(details):
        first = _live_detail(details)
        details.insert(details.index(first) + 1, {**first, "ident": "Dup"})

    _bad_detail(mut)


def test_detail_code_shared_across_phases_accepted():
    m = _manifest()
    codes = {}
    for e in m["detail"]:
        codes.setdefault(e["wire_code"], set()).add(e["phase"])
    assert any(len(phases) > 1 for phases in codes.values())
    genvocab.validate(m)


def test_detail_unknown_phase_rejected():
    _bad_detail(lambda details: _live_detail(details).__setitem__("phase", "NoSuchPhase"))


def test_detail_reserved_code_rejected():
    _bad_detail(lambda details: _live_detail(details).__setitem__("wire_code", 0))


def test_detail_out_of_order_rejected():
    _bad_detail(lambda details: details.insert(0, details.pop()))


def test_detail_duplicate_ident_rejected():
    _bad_detail(lambda details: details[-1].__setitem__("ident", details[0]["ident"]))


def test_detail_missing_field_rejected():
    for field in ("ident", "phase", "wire_code", "label", "doc", "retired"):
        _bad_detail(lambda details, field=field: details[0].pop(field))


def test_detail_non_boolean_retired_rejected():
    _bad_detail(lambda details: details[0].__setitem__("retired", "false"))


def test_live_details_emit_rust_constants_and_every_detail_names_the_host_table():
    m = _manifest()
    rust, klipper = genvocab.emit_rust(m), genvocab.emit_klipper(m)
    phase_codes = {e["ident"]: e["wire_code"] for e in m["phase"]}
    for e in m["detail"]:
        const = genvocab.detail_const_name(e)
        key = (phase_codes[e["phase"]], e["wire_code"])
        assert f"    {key}: {json.dumps(e['label'])},\n" in klipper
        if e["retired"]:
            assert f"pub const {const}:" not in rust
            assert f"\n{const} = " not in klipper
        else:
            assert f"pub const {const}: u8 = {e['wire_code']};\n" in rust
            assert f"\n{const} = {key}\n" in klipper


def test_a_leftover_directory_without_a_package_is_not_a_trace_target(tmp_path):
    leftover = tmp_path / "host/foci-trace/python/foci_trace"
    (leftover / "__pycache__").mkdir(parents=True)

    assert genvocab.trace_out(tmp_path) is None


def test_the_python_package_is_the_trace_target(tmp_path):
    package = tmp_path / "host/foci-trace/python/foci_trace"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")

    assert genvocab.trace_out(tmp_path) == package / "_vocabulary_generated.py"
