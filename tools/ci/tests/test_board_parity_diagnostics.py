"""Unit tests for the board parity gate's diagnostics-state assertion."""

import board_parity

COMMANDS = (
    "tmc_current_step_test",
    "tmc_current_vector_step_test",
    "tmc_current_torque_sample_test",
    "tmc_position_torque_offset_sample_test",
    "tmc_voltage_step_test",
    "tmc_resistance_test",
)
DIAGNOSTIC_REPLIES = (
    "foci_current_step_result",
    "foci_current_vector_step_result",
    "foci_current_torque_sample_pid_result",
    "foci_current_torque_sample_result",
    "foci_current_torque_sample_detail_result",
    "foci_voltage_step_result",
    "foci_voltage_step_detail_result",
    "foci_resistance_profile",
)
COMMISSIONING_REPLIES = ("foci_resistance_run", "foci_resistance_axis")


def _board(commands=(), replies=()):
    return {
        "commands": {f"{name} oid=%c": i for i, name in enumerate(commands)},
        "responses": {f"{name} oid=%c": i for i, name in enumerate(replies)},
        "config": {},
    }


def _with_diagnostics():
    return _board(COMMANDS, DIAGNOSTIC_REPLIES + COMMISSIONING_REPLIES)


def _without_diagnostics():
    return _board((), COMMISSIONING_REPLIES)


def test_diagnostics_on_requires_all_six_commands():
    partial = _board(COMMANDS[:-1], DIAGNOSTIC_REPLIES + COMMISSIONING_REPLIES)

    assert board_parity.check_diagnostics_state("Ouroboros", _with_diagnostics(), True) == []
    problems = board_parity.check_diagnostics_state("Ouroboros", partial, True)
    assert any("tmc_resistance_test" in p for p in problems)


def test_diagnostics_off_rejects_any_present_command():
    leaky = _board(COMMANDS[:1], COMMISSIONING_REPLIES)

    assert board_parity.check_diagnostics_state("Ouroboros", _without_diagnostics(), False) == []
    problems = board_parity.check_diagnostics_state("Ouroboros", leaky, False)
    assert any("tmc_current_step_test" in p for p in problems)


def test_diagnostics_off_requires_commissioning_resistance_replies():
    stripped = _board((), ())

    problems = board_parity.check_diagnostics_state("Ouroboros", stripped, False)
    assert any("foci_resistance_run" in p for p in problems)
    assert any("foci_resistance_axis" in p for p in problems)


def test_diagnostic_replies_follow_the_command_state():
    reply_leak = _board((), DIAGNOSTIC_REPLIES[:1] + COMMISSIONING_REPLIES)

    problems = board_parity.check_diagnostics_state("Ouroboros", reply_leak, False)
    assert any("foci_current_step_result" in p for p in problems)


def test_mixed_boards_fail_parity():
    problems = board_parity.check_diagnostics_boards(
        {"OpenFFBoard": _with_diagnostics(), "Ouroboros": _without_diagnostics()}, True
    )

    assert problems
    assert all("Ouroboros" in p for p in problems)


def test_only_checks_the_named_board():
    boards = {"OpenFFBoard": _with_diagnostics(), "Ouroboros": _without_diagnostics()}

    assert board_parity.check_diagnostics_boards(boards, True, only="OpenFFBoard") == []
    assert board_parity.check_diagnostics_boards(boards, True, only="Ouroboros")
