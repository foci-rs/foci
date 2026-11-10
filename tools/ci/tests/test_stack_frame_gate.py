import pytest
import stack_frame_gate

DISASSEMBLY = """
08000010 <example::domain::helper>:
 8000010: b081          sub sp, #0x4
 8000012: 4770          bx lr
0800f594 <foci_firmware::tmc_control::request::handle_tmc_control_request_with_stages::{{closure}}>:
 800f594: b5f0          push {r4, r5, r6, r7, lr}
 800f596: af03          add r7, sp, #0xc
 800f598: e92d 0f00     push.w {r8, r9, r10, r11}
 800f59c: f5ad 4db5     sub.w sp, sp, #0x5a80
 800f5a0: b08f          sub sp, #0x3c
 800f5a2: 4682          mov r10, r0
0804c71e <main>:
 804c71e: b5b0          push {r4, r5, r7, lr}
 804c720: af02          add r7, sp, #0x8
 804c722: f5ad 4d0f     sub.w sp, sp, #0x8f00
 804c726: b08a          sub sp, #0x28
 804c728: f24e 4017     movw r0, #0xe417
"""


def test_extracts_all_initial_stack_subtractions():
    assert stack_frame_gate.extract_frame_bytes(DISASSEMBLY, "main", exact_symbol=True) == 36_648
    assert (
        stack_frame_gate.extract_frame_bytes(
            DISASSEMBLY,
            "foci_firmware::tmc_control::request::handle_tmc_control_request_with_stages::",
        )
        == 23_228
    )


LOOP_DISASSEMBLY = """
0800105c <core::ptr::drop_glue::<<foci_firmware::tmc_control::control_loop::TmcControlLoop<\
openffboard_fw::board::Board, 1>>::route_request::{closure#0}>>:
 800105c: b081          sub sp, #0x4
08031218 <<foci_firmware::tmc_control::control_loop::TmcControlLoop<\
openffboard_fw::board::Board, 1>>::run::{closure#0}>:
 8031218: b5f0          push {r4, r5, r6, r7, lr}
 803121a: af03          add r7, sp, #0xc
 8031220: f5ad 5d21     sub.w sp, sp, #0x2840
 8031224: b087          sub sp, #0x1c
 8031226: 9123          str r1, [sp, #0x8c]
"""


def test_regex_budget_finds_the_shared_loop_poll_frame_past_drop_glue():
    budget = stack_frame_gate.FrameBudget(
        "tmc_control poll",
        r"^<foci_firmware::tmc_control::control_loop::TmcControlLoop<openffboard_fw::"
        r".*>::run::\{closure#0\}$",
        19_000,
        regex=True,
    )

    ((_, measured),) = stack_frame_gate.measure_budgets(LOOP_DISASSEMBLY, (budget,))

    assert measured == 0x2840 + 0x1C


def test_rejects_missing_named_frame():
    with pytest.raises(ValueError, match="frame not found"):
        stack_frame_gate.extract_frame_bytes(DISASSEMBLY, "missing::frame")


def test_rejects_an_elf_without_the_stack_marker_symbol():
    with pytest.raises(ValueError, match="stack marker symbol"):
        stack_frame_gate.require_marker_symbol(DISASSEMBLY)


def test_accepts_an_elf_with_the_stack_marker_symbol():
    marker_label = (
        "080268d4 <foci_firmware::commissioning::CommissioningEngine::"
        "emit_trace_terminal::{{closure}}>:\n"
    )
    marker_disassembly = DISASSEMBLY + marker_label + (" 80268d4: b081          sub sp, #0x4\n")

    stack_frame_gate.require_marker_symbol(marker_disassembly)


def test_accepts_the_stack_marker_in_the_bracketed_demangling():
    marker_label = (
        "0809ab36 <<foci_firmware::commissioning::CommissioningEngine>::"
        "emit_trace_terminal::<foci_firmware::commissioning::backend::"
        "SharedCommissioningBackend<embedded_hal_bus::spi::exclusive::ExclusiveDevice>>::"
        "{{closure}}>:\n"
    )
    marker_disassembly = DISASSEMBLY + marker_label + (" 809ab36: b081          sub sp, #0x4\n")

    stack_frame_gate.require_marker_symbol(marker_disassembly)


def test_an_optional_budget_is_skipped_when_its_frame_was_inlined():
    budgets = (
        stack_frame_gate.FrameBudget("main", "main", 40_000, exact_symbol=True),
        stack_frame_gate.FrameBudget("inlined", "missing::frame", 1_000, optional=True),
    )

    measurements = stack_frame_gate.measure_budgets(DISASSEMBLY, budgets)

    assert [(budget.label, measured) for budget, measured in measurements] == [
        ("main", 36_648),
        ("inlined", None),
    ]


def test_a_required_budget_still_fails_when_its_frame_is_missing():
    budgets = (stack_frame_gate.FrameBudget("required", "missing::frame", 1_000),)

    with pytest.raises(ValueError, match="frame not found"):
        stack_frame_gate.measure_budgets(DISASSEMBLY, budgets)


def test_budget_failure_reports_measured_and_allowed_bytes():
    failure = stack_frame_gate.check_budget("main", measured=36_648, maximum=30_000)

    assert failure == "main: 36648-byte frame exceeds 30000-byte budget"
