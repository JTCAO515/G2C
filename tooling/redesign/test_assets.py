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

    def test_missing_resource(self):
        self.image.unlink()
        with self.assertRaisesRegex(ValueError, "missing image file"):
            validate(self.resources)

    def test_unregistered_resource(self):
        shutil.copytree(self.imageset, self.imageset.with_name("RDOrphan.imageset"))
        with self.assertRaisesRegex(ValueError, "unregistered catalog assets: RDOrphan"):
            validate(self.resources)

    def test_loose_artwork_cannot_bypass_manifest_or_budget(self):
        from PIL import Image

        stray = self.resources / "unregistered.png"
        with Image.new("RGB", (1600, 1300)) as image:
            image.save(stray, compress_level=0)
        self.assertGreater(stray.stat().st_size, 6_000_000)
        with self.assertRaisesRegex(ValueError, "unregistered image files: unregistered.png"):
            validate(self.resources)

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

    def test_total_limit(self):
        with self.assertRaisesRegex(ValueError, "bitmap budget exceeded"):
            validate(self.resources, budget=self.image.stat().st_size - 1)
