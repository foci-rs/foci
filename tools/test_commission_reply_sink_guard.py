"""Regression guard against removed commissioning reply fragments returning."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPLY_EMITTER_FILES = [
    Path("shared/foci-firmware/src/commission_dispatch/reply_sender.rs"),
    Path("boards/openffboard-fw/src/ankyra/replies.rs"),
    Path("boards/ouroboros-fw/src/ankyra/replies.rs"),
]


def test_reply_emitters_do_not_forward_removed_reply_fragments():
    # These three fragment names are not covered by
    # tools/test_vocabulary_lifecycle_guard.py's retired-vocabulary token
    # scan, unlike the rest of the removed reply family.
    for rel_path in REPLY_EMITTER_FILES:
        text = (ROOT / rel_path).read_text()
        for removed in (
            "structured_boundary",
            "directional_region_core",
            "joint_region",
        ):
            assert removed not in text, f"{rel_path}: retained removed reply fragment {removed}"
