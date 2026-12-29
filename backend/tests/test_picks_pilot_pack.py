"""End-to-end tests for Shanghai + Beijing pilot Lio's Picks overlays and Ed25519 packaging (#3541)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

import pytest
from cj_strict_json import compact
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import picks_pilot_pack as pilot  # noqa: E402
from jt.workbench import picks_protocol as proto  # noqa: E402

SCRIPT = ROOT / "scripts/picks_pilot_pack.py"
NOW = 1_798_000_000  # 2026-12-23 UTC
EXPIRES = NOW + 14 * 86_400


def _sign_with_cli(city: str, overlay_file: Path, out_file: Path, key_file: Path, *, revision: int, issued_at: int = NOW, expires_at: int = EXPIRES, min_build: int = 105) -> dict:
    fd = os.open(key_file, os.O_RDONLY)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                str(SCRIPT),
                "pack",
                "--city",
                city,
                "--overlay",
                str(overlay_file),
                "--revision",
                str(revision),
                "--min-build",
                str(min_build),
                "--issued-at",
                str(issued_at),
                "--expires-at",
                str(expires_at),
                "--out",
                str(out_file),
                "--key-fd",
                str(fd),
            ],
            pass_fds=(fd,),
            capture_output=True,
            text=True,
            check=True,
        )
    finally:
        os.close(fd)
    return json.loads(proc.stdout)


def test_pilot_overlays_validate_strictly_and_keep_unverified_facts_unknown():
    proc = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "validate"],
        capture_output=True,
        text=True,
        check=True,
    )
    report = json.loads(proc.stdout)
    assert report["ok"] is True
    by_city = {item["city"]: item for item in report["cities"]}

    assert set(by_city.keys()) == {"shanghai", "beijing"}
    assert by_city["shanghai"]["entries"] == 47
    assert by_city["shanghai"]["recommended"] == 13
    assert by_city["shanghai"]["unrecommended"] == 34
    assert by_city["shanghai"]["fact_slots"] == 67
    assert by_city["beijing"]["entries"] == 58
    assert by_city["beijing"]["recommended"] == 21
    assert by_city["beijing"]["unrecommended"] == 37
    assert by_city["beijing"]["fact_slots"] == 86

    catalog = proto.load_places_catalog()
    for city in ("shanghai", "beijing"):
        raw = pilot.overlay_path(city).read_bytes()
        doc = proto.validate_overlay(raw, city=city, catalog=catalog)
        expected_core_ids = {
            pid for pid, row in catalog.items()
            if row["city"] == city and row["category"] in ("hotel", "food", "attraction")
        }
        assert set(doc["entries"].keys()) == expected_core_ids
        assert doc["generated_on"] == "2026-12-23"
        for pid, entry in doc["entries"].items():
            assert len(entry["facts"]) == len(proto.CATEGORY_FACT_KEYS[catalog[pid]["category"]])
            for fact in entry["facts"].values():
                assert fact == {"status": "unknown", "verified_on": None, "review_due_on": None}
            if entry["editorial_recommended"]:
                reason = entry["editorial_reason"]
                assert isinstance(reason, str) and "Trade-off:" in reason
                assert len(reason) <= proto.MAX_TEXT_LENGTH
                assert pilot.BANNED_COPY_RE.search(reason) is None
                # Static price bands must never be presented as live rates.
                if "CNY" in reason:
                    assert "not a live rate" in reason
            else:
                assert entry["editorial_reason"] is None


def test_candidates_manifest_and_frozen_places_hash_match_repo():
    proc = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "check-candidates"],
        capture_output=True,
        text=True,
        check=True,
    )
    summary = json.loads(proc.stdout)
    assert summary["ok"] is True
    assert summary["base_places_sha256"] == pilot.EXPECTED_FROZEN_PLACES_SHA256
    assert summary["base_places_total"] == 696
    assert summary["image_manifest_total"] == 474
    assert summary["cities"]["shanghai"] == {
        "accepted": {"hotel": 10, "food": 5, "attraction": 32},
        "priority_hotels": 10,
        "priority_food": 10,
        "images_registered": 32,
        "images_missing": 15,
    }
    assert summary["cities"]["beijing"] == {
        "accepted": {"hotel": 6, "food": 11, "attraction": 41},
        "priority_hotels": 10,
        "priority_food": 10,
        "images_registered": 49,
        "images_missing": 9,
    }
    # Confirm report file mentions image gaps cleanly with zero local host paths.
    report_text = (pilot.PICKS_DIR / "PILOT-SH-BJ.md").read_text(encoding="utf-8")
    for forbidden in ("/Users/", "file:///", str(Path.home())):
        assert forbidden not in report_text

    # Confirm Beijing copy matches base library (typo fix + roast mutton).
    bj_entries = proto.validate_overlay(pilot.overlay_path("beijing").read_bytes(), city="beijing")["entries"]
    assert "Landianchang Station" in bj_entries["pl_bj_haidianyalexuan"]["editorial_reason"]
    assert "Landiancang" not in bj_entries["pl_bj_haidianyalexuan"]["editorial_reason"]
    assert "roast mutton" in bj_entries["pl_bj_baikuilaohao_jiaodaokou"]["editorial_reason"]
    assert "braised lamb" not in bj_entries["pl_bj_baikuilaohao_jiaodaokou"]["editorial_reason"]


def test_committed_cross_language_test_vectors_match_packager_byte_for_byte(tmp_path):
    vectors_path = ROOT / "backend/tests/fixtures/picks_pilot_test_vectors.v1.json"
    vectors = json.loads(vectors_path.read_text(encoding="utf-8"))
    assert vectors["schema"] == "g2c-picks-pilot-test-vectors.1"
    assert "TEST-ONLY" in vectors["purpose"]

    # Deterministic test-only seed; never committed in fixture and never a production or Build 103 key.
    seed = sha256(b"g2c-picks-pilot-e2e-test-only-seed-v1").digest()
    signer = Ed25519PrivateKey.from_private_bytes(seed)
    pub_raw = signer.public_key().public_bytes_raw()
    assert pub_raw != proto.FORBIDDEN_B103_PUBLIC_KEY
    assert b64encode(pub_raw).decode("ascii") == vectors["public_key_b64"]

    key_file = tmp_path / "test_only_seed.bin"
    key_file.write_bytes(seed)
    key_file.chmod(0o600)

    for city in ("shanghai", "beijing"):
        out_file = tmp_path / f"{city}.json"
        _sign_with_cli(
            city,
            pilot.overlay_path(city),
            out_file,
            key_file,
            revision=vectors["revision"],
            issued_at=vectors["issued_at"],
            expires_at=vectors["expires_at"],
            min_build=vectors["min_build"],
        )
        assert out_file.read_text(encoding="utf-8") == vectors["envelopes"][city]
        subprocess.run(
            [
                sys.executable, "-B", str(SCRIPT), "verify",
                "--city", city,
                "--envelope", str(out_file),
                "--public-key-b64", vectors["public_key_b64"],
                "--now", str(vectors["now"]),
                "--min-revision", str(vectors["revision"]),
            ],
            capture_output=True,
            text=True,
            check=True,
        )


def test_cli_hardening_symlinks_output_precheck_and_verify_flags(tmp_path):
    signer = Ed25519PrivateKey.generate()
    pub_b64 = b64encode(signer.public_key().public_bytes_raw()).decode("ascii")
    key_file = tmp_path / "seed.bin"
    key_file.write_bytes(signer.private_bytes_raw())
    key_file.chmod(0o600)

    # Pack succeeds once; second pack to same path fails with output_exists before signing.
    out_file = tmp_path / "shanghai.json"
    _sign_with_cli("shanghai", pilot.overlay_path("shanghai"), out_file, key_file, revision=1)
    fd = os.open(key_file, os.O_RDONLY)
    try:
        exists_proc = subprocess.run(
            [
                sys.executable, "-B", str(SCRIPT), "pack",
                "--city", "shanghai", "--revision", "1",
                "--issued-at", str(NOW), "--expires-at", str(EXPIRES),
                "--out", str(out_file), "--key-fd", str(fd),
            ],
            pass_fds=(fd,), capture_output=True, text=True,
        )
    finally:
        os.close(fd)
    assert exists_proc.returncode == 1 and "output_exists" in exists_proc.stderr

    # Dangling symlink at --out also rejected with output_exists.
    dangling = tmp_path / "dangling.json"
    dangling.symlink_to(tmp_path / "does_not_exist.json")
    fd = os.open(key_file, os.O_RDONLY)
    try:
        sym_out = subprocess.run(
            [
                sys.executable, "-B", str(SCRIPT), "pack",
                "--city", "shanghai", "--revision", "1",
                "--issued-at", str(NOW), "--expires-at", str(EXPIRES),
                "--out", str(dangling), "--key-fd", str(fd),
            ],
            pass_fds=(fd,), capture_output=True, text=True,
        )
    finally:
        os.close(fd)
    assert sym_out.returncode == 1 and "output_exists" in sym_out.stderr

    # Symlink input rejected via O_NOFOLLOW.
    sym_in = tmp_path / "overlay_link.json"
    sym_in.symlink_to(pilot.overlay_path("shanghai"))
    with pytest.raises(OSError):
        pilot._read_regular(sym_in, proto.MAX_OVERLAY_BYTES)

    # verify rejects --min-revision < 1 and conflicting --now + --skip-expiry.
    bad_rev = subprocess.run(
        [
            sys.executable, "-B", str(SCRIPT), "verify",
            "--city", "shanghai", "--envelope", str(out_file),
            "--public-key-b64", pub_b64, "--now", str(NOW), "--min-revision", "0",
        ],
        capture_output=True, text=True,
    )
    assert bad_rev.returncode == 1 and "invalid_min_revision" in bad_rev.stderr

    conflict = subprocess.run(
        [
            sys.executable, "-B", str(SCRIPT), "verify",
            "--city", "shanghai", "--envelope", str(out_file),
            "--public-key-b64", pub_b64, "--now", str(NOW), "--skip-expiry",
        ],
        capture_output=True, text=True,
    )
    assert conflict.returncode == 1 and "conflicting_expiry_flags" in conflict.stderr

    # Default verify (no --now) enforces expiry rather than skipping it.
    expired_out = tmp_path / "expired.json"
    _sign_with_cli(
        "shanghai", pilot.overlay_path("shanghai"), expired_out, key_file,
        revision=1, issued_at=1_700_000_000, expires_at=1_700_003_600,
    )
    default_exp = subprocess.run(
        [
            sys.executable, "-B", str(SCRIPT), "verify",
            "--city", "shanghai", "--envelope", str(expired_out),
            "--public-key-b64", pub_b64,
        ],
        capture_output=True, text=True,
    )
    assert default_exp.returncode == 1 and "expired_or_not_yet_valid" in default_exp.stderr

    # Explicit --skip-expiry skips only expiry check.
    skip_exp = subprocess.run(
        [
            sys.executable, "-B", str(SCRIPT), "verify",
            "--city", "shanghai", "--envelope", str(expired_out),
            "--public-key-b64", pub_b64, "--skip-expiry",
        ],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(skip_exp.stdout)["ok"] is True


def test_pilot_pack_and_verify_ed25519_end_to_end_and_rejections(tmp_path):
    signer = Ed25519PrivateKey.generate()
    other = Ed25519PrivateKey.generate()
    pub_b64 = b64encode(signer.public_key().public_bytes_raw()).decode("ascii")
    other_pub_b64 = b64encode(other.public_key().public_bytes_raw()).decode("ascii")
    b103_pub_b64 = b64encode(proto.FORBIDDEN_B103_PUBLIC_KEY).decode("ascii")

    key_file = tmp_path / "b105_test_seed.bin"
    key_file.write_bytes(signer.private_bytes_raw())
    key_file.chmod(0o600)

    for city, expected_entries in (("shanghai", 47), ("beijing", 58)):
        overlay_file = pilot.overlay_path(city)
        out_file = tmp_path / f"{city}.json"
        pack_res = _sign_with_cli(city, overlay_file, out_file, key_file, revision=1)
        assert pack_res["ok"] is True
        assert pack_res["schema"] == "g2c.content.picks.1"
        assert pack_res["min_build"] == 105
        assert pack_res["payload_sha256"] == sha256(overlay_file.read_bytes()).hexdigest()

        verify_proc = subprocess.run(
            [
                sys.executable, "-B", str(SCRIPT), "verify",
                "--city", city,
                "--envelope", str(out_file),
                "--public-key-b64", pub_b64,
                "--now", str(NOW),
                "--min-revision", "1",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        verified = json.loads(verify_proc.stdout)
        assert verified["ok"] is True
        assert verified["entries"] == expected_entries
        assert verified["manifest"]["city"] == city
        assert verified["manifest"]["revision"] == 1

        # Reject wrong key, B103 key, city mismatch, rollback, and expiry.
        other_city = "beijing" if city == "shanghai" else "shanghai"
        for bad_args, expected_code in (
            (["--city", city, "--public-key-b64", other_pub_b64, "--now", str(NOW)], "invalid_signature"),
            (["--city", city, "--public-key-b64", b103_pub_b64, "--now", str(NOW)], "forbidden_b103_key"),
            (["--city", other_city, "--public-key-b64", pub_b64, "--now", str(NOW)], "city_mismatch"),
            (["--city", city, "--public-key-b64", pub_b64, "--now", str(NOW), "--min-revision", "2"], "revision_rollback"),
            (["--city", city, "--public-key-b64", pub_b64, "--now", str(EXPIRES)], "expired_or_not_yet_valid"),
            (["--city", city, "--public-key-b64", pub_b64, "--now", str(NOW - 1)], "expired_or_not_yet_valid"),
        ):
            bad_proc = subprocess.run(
                [sys.executable, "-B", str(SCRIPT), "verify", "--envelope", str(out_file), *bad_args],
                capture_output=True,
                text=True,
            )
            assert bad_proc.returncode == 1
            assert expected_code in bad_proc.stderr

    # Tampered payload fails digest check.
    sh_env = json.loads((tmp_path / "shanghai.json").read_text(encoding="utf-8"))
    tampered_file = tmp_path / "shanghai.tampered.json"
    tampered_file.write_bytes(compact({**sh_env, "payload": b64encode(b"{}").decode("ascii")}, sort_keys=True))
    tampered_proc = subprocess.run(
        [
            sys.executable, "-B", str(SCRIPT), "verify",
            "--city", "shanghai",
            "--envelope", str(tampered_file),
            "--public-key-b64", pub_b64,
            "--now", str(NOW),
        ],
        capture_output=True,
        text=True,
    )
    assert tampered_proc.returncode == 1 and "digest_mismatch" in tampered_proc.stderr

    # min_build < 105 refused at pack time.
    fd = os.open(key_file, os.O_RDONLY)
    try:
        bad_build = subprocess.run(
            [
                sys.executable, "-B", str(SCRIPT), "pack",
                "--city", "shanghai",
                "--revision", "2",
                "--min-build", "104",
                "--issued-at", str(NOW),
                "--expires-at", str(EXPIRES),
                "--out", str(tmp_path / "bad_build.json"),
                "--key-fd", str(fd),
            ],
            pass_fds=(fd,),
            capture_output=True,
            text=True,
        )
    finally:
        os.close(fd)
    assert bad_build.returncode == 1 and "invalid_min_build" in bad_build.stderr
    assert not (tmp_path / "bad_build.json").exists()

    # Verify canonical manifest JSON matches Swift LioPicksOverlayStore.Manifest.canonicalBytes().
    sample_manifest = {
        "schema": "g2c.content.picks.1",
        "city": "shanghai",
        "revision": 7,
        "min_build": 105,
        "issued_at": NOW,
        "expires_at": EXPIRES,
        "payload_sha256": "a" * 64,
    }
    expected_canonical = (
        f'{{"city":"shanghai","expires_at":{EXPIRES},"issued_at":{NOW},'
        f'"min_build":105,"payload_sha256":"{"a" * 64}","revision":7,"schema":"g2c.content.picks.1"}}'
    ).encode("utf-8")
    assert proto.canonical_manifest_bytes(sample_manifest) == expected_canonical


def test_pilot_validator_rejects_forged_verification_audit_keys_and_banned_terms():
    forged = proto.build_overlay(
        city="shanghai",
        generated_on="2026-12-23",
        entries={
            "pl_sh_puxiwanyi": {
                "editorial_recommended": True,
                "editorial_reason": "Great location. Trade-off: unconfirmed hours.",
                "facts": {
                    "english_front_desk": {
                        "status": "satisfied",
                        "verified_on": "2026-12-23",
                        "review_due_on": "2027-01-22",
                    },
                    "noise_level": {"status": "unknown", "verified_on": None, "review_due_on": None},
                },
            }
        },
    )
    with pytest.raises(proto.PicksProtocolError, match="unverified_fact_must_be_unknown"):
        pilot.validate_pilot_overlay_bytes(forged, city="shanghai", strict_honesty=True)

    missing_tradeoff = proto.build_overlay(
        city="shanghai",
        generated_on="2026-12-23",
        entries={
            "pl_sh_puxiwanyi": {
                "editorial_recommended": True,
                "editorial_reason": "Great rail-friendly location.",
                "facts": {
                    "english_front_desk": {"status": "unknown", "verified_on": None, "review_due_on": None},
                    "noise_level": {"status": "unknown", "verified_on": None, "review_due_on": None},
                },
            }
        },
    )
    with pytest.raises(proto.PicksProtocolError, match="editorial_tradeoff_required"):
        pilot.validate_pilot_overlay_bytes(missing_tradeoff, city="shanghai")

    banned_copy = proto.build_overlay(
        city="shanghai",
        generated_on="2026-12-23",
        entries={
            "pl_sh_puxiwanyi": {
                "editorial_recommended": True,
                "editorial_reason": "Good pick. Trade-off: status is unknown.",
                "facts": {
                    "english_front_desk": {"status": "unknown", "verified_on": None, "review_due_on": None},
                    "noise_level": {"status": "unknown", "verified_on": None, "review_due_on": None},
                },
            }
        },
    )
    with pytest.raises(proto.PicksProtocolError, match="banned_copy_term"):
        pilot.validate_pilot_overlay_bytes(banned_copy, city="shanghai")

    non_canonical = json.dumps(json.loads(pilot.overlay_path("shanghai").read_bytes()), indent=2).encode("utf-8")
    with pytest.raises(proto.PicksProtocolError, match="non_canonical_overlay"):
        pilot.validate_pilot_overlay_bytes(non_canonical, city="shanghai")
