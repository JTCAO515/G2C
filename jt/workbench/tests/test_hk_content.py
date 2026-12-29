"""Local-only release series. The key in each test is generated independently and discarded."""
from base64 import b64decode
import fcntl
from hashlib import sha256
import json
import os
import sys
from types import SimpleNamespace
from uuid import uuid4

from cj_strict_json import compact
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from jt.workbench import hk_content as hk
from jt.workbench.content_release_protocol import (
    ContentError, beijing_hotels, build_payload, envelope, validate, validate_hk,
)

NOW = 1797857400


@pytest.fixture
def local(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "series"
    root.mkdir(mode=0o700)
    signer = Ed25519PrivateKey.generate()
    keyfile = tmp_path / "ephemeral"
    keyfile.touch(mode=0o600)
    keyfile.write_bytes(signer.private_bytes_raw())
    t = SimpleNamespace(root=root, key=signer, keyfile=keyfile, now=NOW, loads=0)
    monkeypatch.setattr(hk, "time", SimpleNamespace(time=lambda: t.now))
    monkeypatch.setattr(hk, "PUBLIC_KEY", signer.public_key().public_bytes_raw())
    read = hk._load_key

    def descriptor(fd):
        assert fd == 3
        t.loads += 1
        with keyfile.open("rb") as f:
            return read(f.fileno())

    monkeypatch.setattr(hk, "_load_key", descriptor)
    return t


def ticket(t):
    return dict(issued_at=t.now, request_id=str(uuid4()), preview_sha256=sha256(uuid4().bytes).hexdigest())


def issue(t, variant):
    args = ticket(t)
    review = hk.preview(t.root, variant, **args)
    assert review["changes"] == ([] if variant == "A" else ["metro_tile", "hotels", "stay_order"])
    assert review["header"] == {"X-G2C-Content": "internal-103"}
    assert not (t.root / variant).exists()
    summary = hk.sign(t.root, variant, **args, approved=review["approval_sha256"])
    assert hk.verify(t.root, variant) == summary
    assert summary["approval_sha256"] == review["approval_sha256"]
    assert summary["payload_sha256"] == review["payload_sha256"]
    assert summary["request_sha256"] == sha256(args["request_id"].encode()).hexdigest()
    assert args["request_id"] not in json.dumps(summary)
    t.now += 1
    return summary


def artifact(t, stage):
    public = t.root / stage / "public"
    raw = (public / "beijing.json").read_bytes()
    assert len(raw) <= 65536
    outer = json.loads(raw)
    plain = b64decode(outer["payload"], validate=True)
    t.key.public_key().verify(b64decode(outer["signature"], validate=True), plain)
    name = json.loads(plain)["metro_tile"]["sha256"] + ".png"
    png = (public / "assets" / name).read_bytes()
    assert hk.verify_artifact(raw, png, variant=stage, now=t.now) == json.loads(plain)
    return raw, png, plain


def test_one_install_a_b_c(local):
    t = local
    result = []
    for index, stage in enumerate(hk.STAGES, 1):
        summary = issue(t, stage)
        raw, png, plain = artifact(t, stage)
        doc = json.loads(plain)
        assert (doc["revision"], doc["min_build"], doc["max_build"]) == (index, 103, 103)
        assert doc["expires_at"] == NOW + hk.LIFETIME and doc["rollout_bps"] == 10000
        assert doc["environment"] == "hk-beta" and doc["channel"] == "internal"
        assert summary["payload_sha256"] == sha256(plain).hexdigest()
        assert summary["manifest_sha256"] == sha256(raw).hexdigest()
        assert summary["asset"] == {"bytes": len(png), "sha256": sha256(png).hexdigest()}
        assert summary["parent_payload_sha256"] == (result[-1][0]["payload_sha256"] if result else None)
        assert not {"request_id", "preview_sha256", "approval_sha256", "device", "identity"}.intersection(doc)
        with pytest.raises(ContentError, match="target"):
            validate(plain, png, beijing_hotels(), t.now)
        result.append((summary, doc, png))
    (a, first, tile), (b, change, photo), (c, restored, last) = result
    assert tile == last == hk.beijing_tile() and photo != tile and c["rollback_of"] == 1
    assert restored == dict(first, revision=3, issued_at=NOW + 2)
    assert tuple(first["stay_order"]) == tuple(hk.B_INTROS)
    assert change["stay_order"] == [first["stay_order"][1], first["stay_order"][0], first["stay_order"][2]]
    assert change["stay_order"][0] == "pl_bj_huaerdaofu"
    for old, new in zip(first["hotels"], change["hotels"], strict=True):
        assert old["id"] == new["id"]
        assert all(old[k] != new[k] for k in ("intro_short_en", "intro_short_zh"))
    assert t.loads == 3
    with pytest.raises(ContentError):
        hk.verify(t.root, "B")


@pytest.mark.parametrize("field,value", [
    ("environment", "local"), ("channel", "external"), ("min_build", 102), ("revision", True),
    ("city", "shanghai"), ("target", "https://example.org/"), ("rollout_bps", 1),
    ("stay_order", []), ("hotels", []), ("metro_tile", None),
])
def test_even_valid_signature_cannot_replace_template(local, field, value):
    t = local
    raw, png, _ = hk._template("A", NOW, NOW + hk.LIFETIME)
    alternate = compact(dict(json.loads(raw), **{field: value}), sort_keys=True)
    with pytest.raises(ContentError):
        hk.verify_artifact(envelope(alternate, t.key.sign(alternate)), png, variant="A", now=NOW)


def test_retained_local_contract_and_reject_cross_environment(local):
    raw = build_payload(revision=1, issued_at=NOW, expires_at=NOW + 10, rollout_bps=10000,
                        hotels=[], stay_order=[])
    assert validate(raw, None, beijing_hotels(), NOW)["environment"] == "local"
    with pytest.raises(ContentError):
        validate_hk(raw, None, beijing_hotels(), NOW)
    with pytest.raises(ContentError):
        hk.verify_artifact(envelope(raw, local.key.sign(raw)), None, variant="A", now=NOW)


def test_no_key_read_until_approval_and_rebuild(local):
    t = local
    args = ticket(t)
    review = hk.preview(t.root, "A", **args)
    for changed in (dict(args, issued_at=NOW-1), dict(args, request_id=str(uuid4())),
                    dict(args, preview_sha256="1"*64)):
        with pytest.raises(ContentError, match="approval_mismatch"):
            hk.sign(t.root, "A", **changed, approved=review["approval_sha256"])
    t.now += 3600
    with pytest.raises(ContentError, match="review_window"):
        hk.sign(t.root, "A", **args, approved=review["approval_sha256"])
    assert t.loads == 0 and not list(t.root.iterdir())


def test_order_and_reuse(local):
    t = local
    for invalid in ("B", "C", "../A", 1):
        with pytest.raises(ContentError):
            hk.preview(t.root, invalid, **ticket(t))
    args = ticket(t)
    gate = hk.preview(t.root, "A", **args)["approval_sha256"]
    hk.sign(t.root, "A", **args, approved=gate)
    t.now += 10
    with pytest.raises(ContentError):
        hk.sign(t.root, "A", **args, approved=gate)
    for key in ("request_id", "preview_sha256"):
        with pytest.raises(ContentError, match="ticket_reused"):
            hk.preview(t.root, "B", **dict(ticket(t), **{key: args[key]}))
    with pytest.raises(ContentError):
        hk.preview(t.root, "B", **dict(ticket(t), issued_at=NOW))
    with pytest.raises(ContentError):
        hk.preview(t.root, "C", **ticket(t))
    assert t.loads == 1


@pytest.mark.parametrize("fault", ["wrong_key", "unsafe_mode", "truncated", "hardlink"])
def test_private_key_rejected_before_output(local, fault):
    t = local
    if fault == "wrong_key":
        t.keyfile.write_bytes(Ed25519PrivateKey.generate().private_bytes_raw())
    elif fault == "unsafe_mode":
        t.keyfile.chmod(0o640)
    elif fault == "truncated":
        t.keyfile.write_bytes(b"x"*31)
    else:
        (t.root.parent / "extra").hardlink_to(t.keyfile)
    with pytest.raises(ContentError):
        issue(t, "A")
    assert not list(t.root.iterdir())


@pytest.mark.parametrize("fault", ["manifest", "asset", "link", "summary", "extra", "expired"])
def test_original_drift_blocks_followup(local, fault):
    t = local
    issue(t, "A")
    public = t.root / "A/public"
    asset, = (public / "assets").iterdir()
    if fault == "expired":
        t.now = NOW + hk.LIFETIME
    elif fault == "link":
        asset.rename(t.root.parent / "copy")
        asset.symlink_to(t.root.parent / "copy")
    elif fault == "extra":
        (public / "unexpected").touch()
    else:
        path = {"asset": asset, "manifest": public / "beijing.json", "summary": public.parent / "summary.json"}[fault]
        path.write_bytes(path.read_bytes()+b" ")
    with pytest.raises((ContentError, OSError)):
        hk.verify(t.root, "A")
    with pytest.raises((ContentError, OSError)):
        hk.preview(t.root, "B", **ticket(t))
    assert t.loads == 1


def test_invalid_signatures_envelope_and_time(local):
    t = local
    issue(t, "A")
    raw, png, plain = artifact(t, "A")
    for value in (raw.replace(b'"payload"', b'"payload":"", "payload"'), raw[:-1], b"a"*65537,
                  envelope(plain, Ed25519PrivateKey.generate().sign(plain)),
                  envelope(plain+b" ", t.key.sign(plain)), envelope(plain, b"0"*63), b'{"payload":"!"}'):
        with pytest.raises(ContentError):
            hk.verify_artifact(value, png, variant="A", now=t.now)
    for now in (NOW-1, NOW+hk.LIFETIME):
        with pytest.raises(ContentError):
            hk.verify_artifact(raw, png, variant="A", now=now)


def test_exclusive_series_and_unresolved_interruption(local, monkeypatch):
    t = local
    fd = os.open(t.root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            hk.preview(t.root, "A", **ticket(t))
    finally:
        os.close(fd)
    original = hk._write

    def interrupt(path, data):
        if path.name == "beijing.json":
            raise OSError("synthetic")
        original(path, data)

    monkeypatch.setattr(hk, "_write", interrupt)
    with pytest.raises(OSError):
        issue(t, "A")
    assert (t.root / ".pending-A").is_dir() and not (t.root / "A").exists()
    with pytest.raises(ContentError):
        hk.preview(t.root, "A", **ticket(t))


def test_cli_preview_sign_verify(local, monkeypatch, capsys):
    args = ["A", "--series", str(local.root)]
    values = ticket(local)
    fields = ["--issued-at", str(NOW), "--request-id", values["request_id"],
              "--preview-sha256", values["preview_sha256"]]
    def call(*cmd):
        monkeypatch.setattr(sys, "argv", ["hk_content", *cmd])
        hk.main()
        return json.loads(capsys.readouterr().out)
    review = call("preview", *args, *fields)
    signed = call("sign", *args, *fields, "--approved", review["approval_sha256"])
    assert call("verify", *args) == signed
    assert "request_id" not in signed and signed["variant"] == "A"


@pytest.mark.parametrize("fault", ["pending", "symlink", "git", "shared", "absolute"])
def test_output_root_is_private_and_empty(local, fault):
    t = local
    if fault == "pending":
        (t.root / ".pending-A").mkdir()
    elif fault == "symlink":
        link = t.root.parent / "alias"
        link.symlink_to(t.root)
        t.root = link
    elif fault == "git":
        (t.root.parent / ".git").touch()
    elif fault == "shared":
        t.root.chmod(0o750)
    else:
        t.root = t.root.relative_to(t.root.parent)
    with pytest.raises(ContentError):
        hk.preview(t.root, "A", **ticket(t))
    assert t.loads == 0


def test_rejected_input_and_changed_catalog(local, monkeypatch):
    t = local
    with pytest.raises(ContentError, match="ticket"):
        hk.preview(t.root, "A", **dict(ticket(t), request_id="arbitrary text"))
    with pytest.raises(ContentError, match="ticket"):
        hk.preview(t.root, "A", **dict(ticket(t), preview_sha256=""))
    with pytest.raises(ContentError, match="review_window"):
        hk.preview(t.root, "A", **dict(ticket(t), issued_at=NOW+1))
    args = ticket(t)
    digest = hk.preview(t.root, "A", **args)["approval_sha256"]
    hotels = hk.beijing_hotel_rows()
    hotels[0]["intro_short_en"] = "Substitution"
    monkeypatch.setattr(hk, "beijing_hotel_rows", lambda: hotels)
    with pytest.raises(ContentError, match="catalog_drift"):
        hk.sign(t.root, "A", **args, approved=digest)
    assert t.loads == 0


def test_hk_authorization_caps_entire_series(local):
    t = local
    t.now = hk.HK_END - 300
    for variant in hk.STAGES:
        assert issue(t, variant)["expires_at"] == hk.HK_END
    t.now = hk.HK_END
    with pytest.raises(ContentError):
        hk.verify(t.root, "C")
    t.root = t.root.parent / "another-series"
    t.root.mkdir(mode=0o700)
    with pytest.raises(ContentError):
        hk.preview(t.root, "A", **ticket(t))
    assert t.loads == 3
