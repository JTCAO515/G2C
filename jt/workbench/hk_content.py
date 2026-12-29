"""JT-20261221-005. Offline only. No staff endpoint imports the signing entry point."""
import argparse
from base64 import b64decode, b64encode
from binascii import Error as Base64Error
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import time

from cj_strict_json import compact
from cj_usage.authorization_deadlines import deadline
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from .content_console import _palace
from .content_release_protocol import (
    FIXED, MAX_BYTES, RESOURCES, ContentError, beijing_hotel_rows, beijing_tile, decode,
    envelope, integer, require, validate_hk,
)


PUBLIC_KEY = b64decode("KWF5UnEtWRD0n9z+ODL/1HuvmnT6tR9HxtqPQ/dvDV8=", validate=True)
ORIGIN = "https://api-beta.go2china.space/v1/app-content/"
STAGES = ("A", "B", "C")
# Frozen catalogue and review CSV, commit 175ac1408. No new claim about service availability.
VERIFIED_AT = 1796616167
LIFETIME = 7 * 86400
REVIEW_WINDOW = 3600
HK_END = int(deadline("hk_demo").timestamp())
B_INTROS = {
    "pl_bj_haidianyalexuan": ("酒店位于海淀区远大路，靠近地铁 12 号线蓝靛厂站。",
                              "On Yuanda Road in Haidian, near Landianchang Station on Line 12."),
    "pl_bj_huaerdaofu": ("酒店位于东城区金鱼胡同，步行可到王府井。",
                         "On Jinyu Hutong in Dongcheng, a short walk from Wangfujing."),
    "pl_bj_shoudujichangwanfeng": ("酒店位于顺义区天竺，靠近北京首都国际机场。",
                                  "In Tianzhu, Shunyi District, near Beijing Capital International Airport."),
}
UUID4 = re.compile("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
HEX = re.compile("[a-f0-9]{64}")


def _sha(raw):
    return sha256(raw).hexdigest()


def _template(variant, issued_at, expires_at):
    """Only trusted repository inputs. Rebuild the closed template even when verifying signed files."""
    require(variant in STAGES, "variant")
    require(expires_at <= HK_END, "hk_deadline")
    rows = tuple(row for row in beijing_hotel_rows() if row["id"] in B_INTROS)
    originals = [{k: row[k] for k in ("id", "intro_short_zh", "intro_short_en")} for row in rows]
    require(_sha(compact(originals, sort_keys=True)) ==
            "b272dfc876b821aa9994e4e92194c865e9c63acd92173f6e51792003d6ac30dd", "catalog_drift")
    ids = tuple(row["id"] for row in rows)
    png = beijing_tile()
    require(_sha(png) == "8fdb91f52d5554f67357d7eb697ee10d33390363c198969370d7d0b46622c059", "tile_drift")
    order = list(ids)
    if variant == "B":
        photo = RESOURCES / "LioSignInPhotos.xcassets/SignInPhoto-forbidden.imageset/forbidden.jpg"
        require(_sha(photo.read_bytes()) ==
                "48288b5677a315dfec3de07b4b491866823091156c5990815668e73b51319419", "photo_drift")
        png = _palace()
        order[0], order[1] = order[1], order[0]
        for item in originals:
            item["intro_short_zh"], item["intro_short_en"] = B_INTROS[item["id"]]
    hotels = [dict(item, verified_at=VERIFIED_AT, valid_until=expires_at,
                   source="bj-places-175ac1408-" + item["id"]) for item in originals]
    data = dict(FIXED, environment="hk-beta", revision=STAGES.index(variant) + 1,
                issued_at=issued_at, expires_at=expires_at, rollout_bps=10000,
                metro_tile={"bytes": len(png), "sha256": _sha(png)}, hotels=hotels, stay_order=order)
    return compact(data, sort_keys=True), png, ids


def _base64(value):
    require(type(value) is str, "base64")
    try:
        raw = b64decode(value, validate=True)
    except (Base64Error, ValueError):
        raise ContentError("base64") from None
    require(b64encode(raw).decode("ascii") == value, "base64")
    return raw


def verify_artifact(manifest: bytes, png: bytes, *, variant: str, now: int) -> dict:
    """Check bytes from an offline bundle or a coordinator's separate GET. No network access."""
    outer = decode(manifest)
    require(outer.keys() == {"payload", "signature"}, "envelope")
    raw, signature = _base64(outer["payload"]), _base64(outer["signature"])
    require(len(signature) == 64 and manifest == envelope(raw, signature), "envelope")
    try:
        Ed25519PublicKey.from_public_bytes(PUBLIC_KEY).verify(signature, raw)
    except InvalidSignature:
        raise ContentError("signature") from None
    data = decode(raw)
    require(type(data.get("issued_at")) is int and type(data.get("expires_at")) is int, "lifetime")
    expected, tile, ids = _template(variant, data["issued_at"], data["expires_at"])
    require(raw == expected and png == tile, "template_mismatch")
    data = validate_hk(raw, png, ids, now)
    require(data["expires_at"] - data["issued_at"] <= LIFETIME, "lifetime")
    return data


def _read(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit, "artifact_file")
        raw = stream.read(limit + 1)
    require(len(raw) == info.st_size, "artifact_size")
    return raw


def _files(path, names):
    require(stat.S_ISDIR(path.lstat().st_mode) and {p.name for p in path.iterdir()} == names, "artifact_set")


def _summary(raw, manifest, variant, review):
    data = decode(raw)
    return dict(variant=variant, revision=data["revision"], issued_at=data["issued_at"],
                request_sha256=review["request_sha256"], preview_sha256=review["preview_sha256"],
                approval_sha256=review["approval_sha256"],
                expires_at=data["expires_at"], payload_sha256=_sha(raw), manifest_sha256=_sha(manifest),
                asset=data["metro_tile"], parent_payload_sha256=review["parent_payload_sha256"],
                rollback_of=1 if variant == "C" else None)


def _review(raw, variant, request_sha256, preview_sha256, previous, before):
    data = decode(raw)
    changes = [field for field in ("metro_tile", "hotels", "stay_order")
               if before and before[field] != data[field]]
    review = dict(request_sha256=request_sha256, preview_sha256=preview_sha256, variant=variant,
                  changes=changes, from_variant=previous["variant"] if previous else "bundled",
                  header={"X-G2C-Content": "internal-103"},
                  parent_payload_sha256=previous["payload_sha256"] if previous else None,
                  public_key_sha256=_sha(PUBLIC_KEY), payload_sha256=_sha(raw),
                  target=ORIGIN + "beijing.json", payload=data, before=before)
    review["approval_sha256"] = _sha(compact(review, sort_keys=True))
    return review


def _verify_series(root, count, now, *, pending_request=None, pending_preview=None):
    """The private series is append-only. Never advance across a lost, stale or substituted predecessor."""
    _files(root, set(STAGES[:count]))
    previous = before = None
    requests, previews = {pending_request}, {pending_preview}
    for stage in STAGES[:count]:
        folder = root / stage
        public = folder / "public"
        _files(folder, {"public", "summary.json"})
        _files(public, {"assets", "beijing.json"})
        manifest = _read(public / "beijing.json", MAX_BYTES)
        raw = _base64(decode(manifest).get("payload"))
        asset = decode(raw).get("metro_tile")
        require(type(asset) is dict and type(asset.get("sha256")) is str and HEX.fullmatch(asset["sha256"]), "asset_id")
        name = asset["sha256"] + ".png"
        _files(public / "assets", {name})
        png = _read(public / "assets" / name, 2097152)
        data = verify_artifact(manifest, png, variant=stage, now=now)
        if previous is None:
            require(data["expires_at"] == min(data["issued_at"] + LIFETIME, HK_END), "baseline_deadline")
        else:
            require(data["issued_at"] > previous["issued_at"] and data["expires_at"] == previous["expires_at"],
                    "series_time")
        saved = _read(folder / "summary.json", MAX_BYTES)
        record = decode(saved)
        request, preview_hash = record.get("request_sha256"), record.get("preview_sha256")
        require(all(type(v) is str and HEX.fullmatch(v) for v in (request, preview_hash)), "summary")
        require(request not in requests and preview_hash not in previews, "ticket_reused")
        requests.add(request)
        previews.add(preview_hash)
        review = _review(raw, stage, request, preview_hash, previous, before)
        previous = _summary(raw, manifest, stage, review)
        require(saved == compact(previous, sort_keys=True), "summary")
        before = data
    return previous, before


def _candidate(root, variant, issued_at, request_id, preview_sha256, now):
    require(variant in STAGES and type(request_id) is str and UUID4.fullmatch(request_id)
            and type(preview_sha256) is str and HEX.fullmatch(preview_sha256), "ticket")
    require(integer(issued_at, now - REVIEW_WINDOW + 1, now), "review_window")
    index = STAGES.index(variant)
    request = _sha(request_id.encode("ascii"))
    previous, before = _verify_series(root, index, now, pending_request=request, pending_preview=preview_sha256)
    if previous:
        require(issued_at > previous["issued_at"], "non_increasing_time")
    expiry = previous["expires_at"] if previous else min(issued_at + LIFETIME, HK_END)
    raw, png, ids = _template(variant, issued_at, expiry)
    validate_hk(raw, png, ids, now)
    review = _review(raw, variant, request, preview_sha256, previous, before)
    return review, raw, png


def _load_key(fd):
    # FD 3 is opened by the approved offline operator. No secret in argv, environment or output.
    info = os.fstat(fd)
    require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1
            and stat.S_IMODE(info.st_mode) == 0o600 and info.st_size == 32, "private_key_file")
    secret = os.pread(fd, 33, 0)
    require(len(secret) == 32, "private_key_file")
    key = Ed25519PrivateKey.from_private_bytes(secret)
    require(key.public_key().public_bytes_raw() == PUBLIC_KEY, "wrong_key")
    return key


@contextmanager
def _locked(root):
    require(root.is_absolute() and root.resolve() == root and not any(
        (p / ".git").exists() for p in (root, *root.parents)), "private_series")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        require(info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700, "private_series")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def preview(root, variant, *, issued_at, request_id, preview_sha256):
    with _locked(root):
        return _candidate(root, variant, issued_at, request_id, preview_sha256, int(time.time()))[0]


def sign(root, variant, *, issued_at, request_id, preview_sha256, approved):
    with _locked(root):
        review, raw, png = _candidate(root, variant, issued_at, request_id, preview_sha256, int(time.time()))
        require(approved == review["approval_sha256"], "approval_mismatch")
        key = _load_key(3)
        manifest = envelope(raw, key.sign(raw))
        verify_artifact(manifest, png, variant=variant, now=int(time.time()))
        summary = _summary(raw, manifest, variant, review)
        pending = root / (".pending-" + variant)
        pending.mkdir(mode=0o700)
        public = pending / "public"
        public.mkdir()
        (public / "assets").mkdir()
        _write(public / "assets" / (summary["asset"]["sha256"] + ".png"), png)
        _write(public / "beijing.json", manifest)
        _write(pending / "summary.json", compact(summary, sort_keys=True))
        for folder in (public / "assets", public, pending):
            _sync(folder)
        pending.rename(root / variant)
        _sync(root)
        return _verify_series(root, STAGES.index(variant) + 1, int(time.time()))[0]


def verify(root, variant):
    require(variant in STAGES, "variant")
    with _locked(root):
        return _verify_series(root, STAGES.index(variant) + 1, int(time.time()))[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("preview", "sign", "verify"):
        sub = commands.add_parser(action, allow_abbrev=False)
        sub.add_argument("variant", choices=STAGES)
        sub.add_argument("--series", type=Path, required=True)
        if action != "verify":
            sub.add_argument("--issued-at", type=int, required=True)
            sub.add_argument("--request-id", required=True)
            sub.add_argument("--preview-sha256", required=True)
        if action == "sign":
            sub.add_argument("--approved", required=True)
    args = vars(parser.parse_args())
    action = args.pop("command")
    root = args.pop("series")
    try:
        result = {"preview": preview, "sign": sign, "verify": verify}[action](root, **args)
    except (OSError, ContentError) as error:
        parser.exit(1, (str(error) if isinstance(error, ContentError) else "offline_io_check_original") + "\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
