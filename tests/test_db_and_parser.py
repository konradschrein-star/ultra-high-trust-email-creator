"""Unit tests for AliasPoolDB, Unicode normalization, and AX frame conversion."""
from __future__ import annotations

from pathlib import Path

from uht_email.db import AliasPoolDB, extract_icloud_email, normalize_text
from uht_email.phone_client import ax_frame_to_norm_center


def test_normalize_and_extract_handles_apple_invisible_unicode() -> None:
    # Apple inserts U+2060 WORD JOINER before @icloud.com and U+2011 NON-BREAKING HYPHEN in German labels
    raw_modal = "You can add a note.\n\nsample.alias-4k\u2060@icloud.com"
    assert extract_icloud_email(raw_modal, exclude_primary="owner@icloud.com") == "sample.alias-4k@icloud.com"
    assert extract_icloud_email("Forward to owner@icloud.com", exclude_primary="owner@icloud.com") is None
    assert normalize_text("E\u2011Mail\u2011Adresse verbergen") == "E-Mail-Adresse verbergen"


def test_ax_frame_to_norm_center() -> None:
    x, y = ax_frame_to_norm_center("{{20, 150}, {374, 90}}", logical_viewport=(414.0, 896.0))
    assert abs(x - 0.5) < 0.001
    assert abs(y - (195.0 / 896.0)) < 0.001


def test_atomic_claim_reserve_release_and_virgin_filter(tmp_path: Path) -> None:
    db_file = tmp_path / "pool.db"
    json_file = tmp_path / "pool.json"
    with AliasPoolDB(db_path=db_file, json_mirror=json_file) as db:
        assert db.upsert_alias("old.one-1a@icloud.com", "1", source="iphone_hide_my_email_existing") is True
        assert db.upsert_alias("fresh.two-2b@icloud.com", "gm002", source="iphone11pm_hide_my_email") is True
        assert db.upsert_alias("fresh.three-3c@icloud.com", "gm003", source="iphone11pm_hide_my_email") is True
        assert db.next_label_index() == 4

        # Virgin-only skips existing harvested alias
        c1 = db.claim(slot="SLOT-01", target_email="alpha@gmail.com", virgin_only=True)
        assert c1 is not None
        assert c1["email"] == "fresh.two-2b@icloud.com"
        assert c1["reused_existing_assignment"] is False

        # Claiming again for same target is idempotent
        c1_again = db.claim(slot="SLOT-01", target_email="alpha@gmail.com", virgin_only=True)
        assert c1_again is not None
        assert c1_again["email"] == "fresh.two-2b@icloud.com"
        assert c1_again["reused_existing_assignment"] is True

        # Reserve + release returns alias to available
        res = db.reserve(slot="SLOT-02", target_email="beta@gmail.com")
        assert res == "old.one-1a@icloud.com"
        assert db.stats()["reserved"] == 1
        assert db.release("old.one-1a@icloud.com") is True
        assert db.stats()["available"] == 2
        assert json_file.exists()
