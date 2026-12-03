"""The default Python suite runs these checks against the actual bundled assets."""

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tooling.redesign.check_assets import CATALOG, FIXTURE_ID, RESOURCES, dominant, read_json, validate


class HowToTests(unittest.TestCase):
    def test_bundled_how_to_cards(self):
        from tooling.redesign.check_howto import validate_howto

        self.assertEqual(validate_howto(), (12, 41))


class RedesignAssetTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.resources = Path(scratch.name)
        self.manifest = self.resources / "assets.v1.json"
        source = RESOURCES / CATALOG / "Options/RDAssetFixture.imageset"
        self.imageset = self.resources / CATALOG / "Options" / source.name
        shutil.copytree(source, self.imageset)
        self.row = next(row for row in read_json(RESOURCES / self.manifest.name) if row["id"] == FIXTURE_ID)
        self.manifest.write_text(json.dumps([self.row]))
        self.image = self.imageset / "RDAssetFixture.heic"

    def test_repo_manifest_and_bundle(self):
        self.assertGreaterEqual(validate()[0], 1)

    def test_fixture_decodes_and_reports_its_average(self):
        self.assertEqual(validate(self.resources), (1, self.image.stat().st_size))
        self.assertEqual(dominant(self.image), self.row["dominant"])

    def test_missing_field(self):
        self.row.pop("alt_en")
        self.manifest.write_text(json.dumps([self.row]))
        with self.assertRaisesRegex(ValueError, "missing fields alt_en"):
            validate(self.resources)

    def test_invalid_json_cannot_hide_behind_an_ignored_or_duplicate_field(self):
        valid = json.dumps(self.row)
        cases = (
            ('[{"asset": "RDMissingArtwork", ' + valid[1:] + ']', "duplicate artwork JSON key"),
            ('[{"unused": NaN, ' + valid[1:] + ']', "non-finite artwork JSON number"),
            (json.dumps([{**self.row, "prompt": "\ud800"}]), "invalid artwork JSON scalar"),
            ('[{"unused": 1e999, ' + valid[1:] + ']', "invalid artwork JSON scalar"),
        )
        for manifest, error in cases:
            with self.subTest(error=error):
                self.manifest.write_text(manifest)
                with self.assertRaisesRegex(ValueError, error):
                    validate(self.resources)

    def test_missing_resource(self):
        self.image.unlink()
        with self.assertRaisesRegex(ValueError, "missing image file"):
            validate(self.resources)

    def test_asset_groups_keep_flat_lookup_names(self):
        group_metadata = self.imageset.parent / "Contents.json"
        for flag in (True, 1):
            with self.subTest(flag=flag):
                group_metadata.write_text(json.dumps({"properties": {"provides-namespace": flag}}))
                with self.assertRaisesRegex(ValueError, "namespaced asset catalog group"):
                    validate(self.resources)

    def test_unregistered_resource(self):
        shutil.copytree(self.imageset, self.imageset.with_name("RDOrphan.imageset"))
        with self.assertRaisesRegex(ValueError, "unregistered catalog assets: RDOrphan"):
            validate(self.resources)

    def test_loose_artwork_cannot_bypass_manifest_or_budget(self):
        from PIL import Image

        png = self.resources / "unregistered.png"
        with Image.new("RGB", (1600, 1300)) as image:
            image.save(png, compress_level=0)
        self.assertGreater(png.stat().st_size, 6_000_000)
        fonts = self.resources / "Fonts"
        fonts.mkdir()
        stray = png
        for path in (png, self.resources / "unregistered", self.resources / "unregistered.bin",
                     fonts / "OFL.txt", self.resources / "NOTICE.md"):
            with self.subTest(path=path.name):
                stray.rename(path)
                stray = path
                with self.assertRaisesRegex(ValueError, "unregistered resource files"):
                    validate(self.resources)

    def test_binary_data_cannot_be_marked_as_documentation(self):
        notice = self.resources / "NOTICE.md"
        # OpenEXR is understood by ImageIO; a Pillow-only probe misses its binary signature.
        notice.write_bytes(bytes.fromhex("762f310102000000"))
        with self.assertRaisesRegex(ValueError, "unregistered resource files: NOTICE.md"):
            validate(self.resources)

    def test_expected_support_resources_can_ship_alongside_images(self):
        (self.resources / "NOTICE.md").write_text("# Artwork sources")
        (self.resources / "LioHowTo.v1.json").write_text("[]")
        fonts = self.resources / "Fonts"
        fonts.mkdir()
        (fonts / "OFL.txt").write_text("SIL Open Font License")
        self.assertEqual(validate(self.resources)[0], 1)

    def test_wrong_dimensions(self):
        self.row["width"] = 49
        self.manifest.write_text(json.dumps([self.row]))
        with self.assertRaisesRegex(ValueError, "dimensions must fit"):
            validate(self.resources)

    def test_individual_limit(self):
        with self.image.open("ab") as handle:
            handle.write(b"\0" * 30_000)
        with self.assertRaisesRegex(ValueError, "exceeds 30000 bytes"):
            validate(self.resources)

    def test_ra4_budget_exception_is_bound_to_the_approved_original(self):
        row = next(row for row in read_json(RESOURCES / self.manifest.name) if row["id"] == "lio.eyes.closed")
        source = RESOURCES / CATALOG / "Lio/RDLioEyesClosed.imageset"
        imageset = self.resources / CATALOG / "Lio" / source.name
        shutil.copytree(source, imageset)
        original = imageset / "RDLioEyesClosed.png"
        original_size = original.stat().st_size
        normal_size = self.image.stat().st_size

        self.manifest.write_text(json.dumps([self.row, row]))
        self.assertEqual(validate(self.resources, budget=normal_size), (2, normal_size + original_size))
        with self.assertRaisesRegex(ValueError, "bitmap budget exceeded"):
            validate(self.resources, budget=normal_size - 1)

        for replacement, message in (
            ({"id": "unapproved.sticker"}, "exceeds 90000 bytes"),
            ({"approved_by": "JT 2026-12-03"}, "expected RA-4 approval"),
        ):
            with self.subTest(replacement=replacement):
                self.manifest.write_text(json.dumps([self.row, {**row, **replacement}]))
                with self.assertRaisesRegex(ValueError, message):
                    validate(self.resources)

        self.manifest.write_text(json.dumps([self.row, row]))
        with original.open("ab") as handle:
            handle.write(b"\0")
        with self.assertRaisesRegex(ValueError, "bytes do not match the approved RA-4 original"):
            validate(self.resources)

    def test_total_limit(self):
        with self.assertRaisesRegex(ValueError, "bitmap budget exceeded"):
            validate(self.resources, budget=self.image.stat().st_size - 1)
