"""Gate: foci-firmware modules depend downward only.

The firmware layers, lowest first, are `commissioning`, `commission_dispatch` and
`tmc_control`. A lower layer must not name a higher one in production code:

- `commissioning` must not name `commission_dispatch` or `tmc_control`.
- `commission_dispatch` must not name `tmc_control`.

The gate skips test code: `#[cfg(test)]` items and files declared only behind
`#[cfg(test)] mod name;`. It also ignores comments and strings. Every other mention of a
higher layer is reported, so test code may cross layers and production code may not.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from status_flags_clear_gate import strip_cfg_test_items

FORBIDDEN = {
    "commissioning": ("commission_dispatch", "tmc_control"),
    "commission_dispatch": ("tmc_control",),
}

MOD_DECLARATION = re.compile(r"((?:#\[[^\]]*\]\s*)*)(?:pub(?:\([a-z]+\))?\s+)?mod\s+(\w+)\s*;")
CFG_TEST = "#[cfg(test)]"
CHAR_LITERAL = re.compile(r"'(?:\\[^']+|[^\\'])'")
PATH_ATTR = re.compile(r'#\[path\s*=\s*"([^"]+)"\]')


def strip_comments_and_strings(source: str, *, strings: bool = True) -> str:
    """Blank comments, and string literals unless `strings` is false, keeping line numbers."""

    out = list(source)
    length = len(source)
    pos = 0
    while pos < length:
        end = None
        if source.startswith("//", pos):
            newline = source.find("\n", pos)
            end = length if newline < 0 else newline
        elif source.startswith("/*", pos):
            close = source.find("*/", pos + 2)
            end = length if close < 0 else close + 2
        elif source[pos] == "'" and (literal := CHAR_LITERAL.match(source, pos)):
            pos = literal.end()
            continue
        elif strings and source[pos] == '"':
            cursor = pos + 1
            while cursor < length and source[cursor] != '"':
                cursor += 2 if source[cursor] == "\\" else 1
            end = min(cursor + 1, length)
        if end is None:
            pos += 1
            continue
        for index in range(pos, end):
            if out[index] != "\n":
                out[index] = " "
        pos = end
    return "".join(out)


def test_only_paths(src_root: Path) -> set[Path]:
    """Files and directories reached only through `#[cfg(test)] mod name;` declarations."""

    test_targets: set[Path] = set()
    production_targets: set[Path] = set()
    for path in src_root.rglob("*.rs"):
        declarations = strip_comments_and_strings(path.read_text(), strings=False)
        for match in MOD_DECLARATION.finditer(declarations):
            attrs, name = match.group(1), match.group(2)
            targets = production_targets if CFG_TEST not in attrs else test_targets
            override = PATH_ATTR.search(attrs)
            base = path.parent if path.name in ("mod.rs", "lib.rs") else path.with_suffix("")
            if override:
                targets.add(path.parent / override.group(1))
                continue
            targets.update((base / f"{name}.rs", base / name / "mod.rs", base / name))
    return test_targets - production_targets


def is_skipped(path: Path, skipped: set[Path]) -> bool:
    return any(path == entry or entry in path.parents for entry in skipped)


def find_violations(source: str, forbidden: tuple[str, ...]) -> list[tuple[int, str]]:
    """Return (1-based line, module) for each production mention of a forbidden module."""

    code = strip_cfg_test_items(strip_comments_and_strings(source))
    found = []
    for module in forbidden:
        for match in re.finditer(rf"\b{module}\b", code):
            found.append((code.count("\n", 0, match.start()) + 1, module))
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workspace-root",
        type=Path,
        default=Path(__file__).resolve().parents[2],
        help="Path to the foci workspace root.",
    )
    args = parser.parse_args(argv)
    src_root = args.workspace_root / "shared" / "foci-firmware" / "src"
    skipped = test_only_paths(src_root)
    failures = []
    for layer, forbidden in FORBIDDEN.items():
        layer_files = [src_root / f"{layer}.rs", *(src_root / layer).rglob("*.rs")]
        for path in sorted(path for path in layer_files if path.is_file()):
            if is_skipped(path, skipped):
                continue
            for line, module in find_violations(path.read_text(), forbidden):
                relative = path.relative_to(args.workspace_root)
                failures.append(f"{relative}:{line}: {layer} names {module}")
    for failure in failures:
        print(f"FAIL: {failure}")
    if not failures:
        print("Module layering gate passed: commissioning < commission_dispatch < tmc_control.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
