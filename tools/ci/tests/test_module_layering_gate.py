from pathlib import Path

import module_layering_gate as gate

PRODUCTION_WITH_INLINE_TESTS = """
use crate::commissioning::types::StepResult;
use crate::tmc_control::interlock::clear;

// crate::tmc_control mentioned in a comment is not a dependency.
const NOTE: &str = "tmc_control in a string is not a dependency either";

#[cfg(test)]
mod tests {
    use crate::tmc_control::test_spi::MockRawSpi;
}
"""


def write(root: Path, relative: str, text: str) -> None:
    path = root / "shared" / "foci-firmware" / "src" / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def test_find_violations_reports_only_production_mentions():
    found = gate.find_violations(PRODUCTION_WITH_INLINE_TESTS, ("tmc_control",))
    assert found == [(3, "tmc_control")]


def test_find_violations_does_not_match_longer_identifiers():
    found = gate.find_violations("fn tmc_control_loop() {}", ("tmc_control",))
    assert found == []


def test_files_behind_a_cfg_test_module_declaration_are_skipped(tmp_path):
    write(tmp_path, "commissioning/mod.rs", "#[cfg(test)]\nmod test_support;\n")
    write(tmp_path, "commissioning/test_support.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commissioning/engine.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 1


def test_gate_passes_when_only_test_code_crosses_layers(tmp_path, capsys):
    write(tmp_path, "commissioning/mod.rs", "#[cfg(test)]\nmod test_support;\n")
    write(tmp_path, "commissioning/test_support.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "use crate::commissioning::y;\n")
    write(tmp_path, "tmc_control/mod.rs", "use crate::commission_dispatch::z;\n")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 0
    assert "passed" in capsys.readouterr().out


def test_commission_dispatch_may_not_name_tmc_control(tmp_path, capsys):
    write(tmp_path, "commissioning/mod.rs", "")
    write(tmp_path, "commission_dispatch/restore.rs", "use crate::tmc_control::lifecycle;\n")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 1
    assert "commission_dispatch names tmc_control" in capsys.readouterr().out


def test_attribute_like_text_in_comments_and_strings_does_not_hide_production_code():
    source = """
// #[cfg(test)]
const EXAMPLE: &str = "#[cfg(test)]";
use crate::tmc_control::interlock::clear;
"""
    assert gate.find_violations(source, ("tmc_control",)) == [(4, "tmc_control")]


def test_a_commented_out_test_module_declaration_does_not_skip_the_file(tmp_path):
    write(tmp_path, "commissioning/mod.rs", "// #[cfg(test)]\n// mod engine;\n")
    write(tmp_path, "commissioning/engine.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 1


def test_a_layer_root_file_is_scanned(tmp_path, capsys):
    write(tmp_path, "commissioning.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 1
    assert "commissioning.rs" in capsys.readouterr().out


def test_a_path_attribute_on_a_test_module_skips_the_named_file(tmp_path):
    write(
        tmp_path,
        "commissioning/mod.rs",
        '#[cfg(test)]\n#[path = "phase_emission_tests.rs"]\nmod phase_emission_tests;\n',
    )
    write(tmp_path, "commissioning/phase_emission_tests.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 0


def test_a_module_also_declared_in_production_is_not_skipped(tmp_path):
    write(
        tmp_path,
        "commissioning/mod.rs",
        '#[cfg(test)]\nmod engine;\n#[path = "engine.rs"]\nmod engine_again;\n',
    )
    write(tmp_path, "commissioning/engine.rs", "use crate::tmc_control::x;\n")
    write(tmp_path, "commission_dispatch/mod.rs", "")
    write(tmp_path, "tmc_control/mod.rs", "")

    assert gate.main(["--workspace-root", str(tmp_path)]) == 1


def test_a_quote_character_literal_does_not_start_a_string():
    source = """
let quoted = line.split('"');
use crate::tmc_control::interlock::clear;
"""
    assert gate.find_violations(source, ("tmc_control",)) == [(3, "tmc_control")]


def test_a_lifetime_is_not_mistaken_for_a_character_literal():
    source = """
fn pick<'a>(x: &'a str) -> &'a str { x }
use crate::tmc_control::interlock::clear;
"""
    assert gate.find_violations(source, ("tmc_control",)) == [(3, "tmc_control")]


SOURCE_WITH_TEST_ITEMS = """
use foci_tmc4671::registers::STATUS_FLAGS;

#[cfg(test)]
fn helper_before_production() -> u32 {
    STATUS_FLAGS.addr() // not a write
}

pub async fn clear(tmc: &mut T) {
    tmc.write_register(STATUS_FLAGS, 0).await;
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn writes_status_flags() {
        backend.write_register(STATUS_FLAGS, 0).await;
    }
}
"""


def test_strip_cfg_test_items_removes_attributed_fns_and_modules():
    stripped = gate.strip_cfg_test_items(SOURCE_WITH_TEST_ITEMS)
    assert "helper_before_production" not in stripped
    assert "mod tests" not in stripped
    assert "pub async fn clear" in stripped


UNBALANCED_BRACE_STRING_LITERAL = """
#[cfg(test)]
mod tests {
    #[test]
    fn splits_on_a_bare_closing_brace() {
        let body = source.split("\\n}\\n").next().unwrap();
    }
}

pub fn production() {}
"""


def test_strip_cfg_test_items_survives_a_bare_brace_inside_a_string_literal():
    stripped = gate.strip_cfg_test_items(UNBALANCED_BRACE_STRING_LITERAL)
    assert "splits_on_a_bare_closing_brace" not in stripped
    assert "pub fn production" in stripped
