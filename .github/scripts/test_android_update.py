import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("publisher", Path(__file__).with_name("publish_android_update.py"))
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class AndroidUpdatePayloadTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.apk = self.directory / "BetaMovies-1.0.10.apk"
        self.apk.write_bytes(b"signed APK fixture")
        self.manifest = {
            "applicationId": "ro.gametrack.betamovies",
            "versionCode": 11,
            "versionName": "1.0.10",
            "minSdk": 23,
            "apkUrl": "https://github.com/boyfromhell/betamovies/releases/download/android-latest/BetaMovies-1.0.10.apk",
            "size": self.apk.stat().st_size,
            "sha256": hashlib.sha256(self.apk.read_bytes()).hexdigest(),
        }

    def validate(self):
        (self.directory / "latest.json").write_text(json.dumps(self.manifest))
        return publisher.validate_payload(self.directory, "boyfromhell/betamovies")

    def test_accepts_the_complete_matching_package(self):
        manifest, apk = self.validate()
        self.assertEqual(self.manifest, manifest)
        self.assertEqual(self.apk, apk)

    def test_rejects_a_corrupt_or_truncated_apk(self):
        self.apk.write_bytes(b"modified fixture")
        with self.assertRaises(ValueError):
            self.validate()
        self.manifest["size"] = self.apk.stat().st_size
        with self.assertRaises(ValueError):
            self.validate()

    def test_rejects_a_missing_apk(self):
        self.apk.unlink()
        with self.assertRaises(ValueError):
            self.validate()

    def test_rejects_an_unrelated_package_or_destination(self):
        for key, value in (("applicationId", "com.example.other"), ("apkUrl", "https://other.example/update.apk")):
            with self.subTest(key=key):
                original = self.manifest[key]
                self.manifest[key] = value
                with self.assertRaises(ValueError):
                    self.validate()
                self.manifest[key] = original

    def test_rejects_invalid_versions_and_non_integer_metadata(self):
        for key, value in (("versionName", "../other"), ("versionCode", 0), ("versionCode", True), ("minSdk", "23"), ("size", -1)):
            with self.subTest(key=key, value=value):
                original = self.manifest[key]
                self.manifest[key] = value
                with self.assertRaises(ValueError):
                    self.validate()
                self.manifest[key] = original


if __name__ == "__main__":
    unittest.main()
