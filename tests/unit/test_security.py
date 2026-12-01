import tempfile
import unittest

from pathlib import Path

from backend.engines.security.scanner import inspect_source


class SecurityTests(unittest.TestCase):

    def setUp(self):

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        for name in (
            "applications",
            "infrastructure",
            "config"
        ):
            (self.root / name).mkdir()

        self.file = self.root / "applications/test.py"

    def test_clean_source(self):

        self.file.write_text("value = 123\n")

        self.assertTrue(
            inspect_source(self.root)["release_permitted"]
        )

    def test_github_token_detected(self):

        token = "gh" + "p_" + "X" * 36

        self.file.write_text(
            "token = " + repr(token)
        )

        result = inspect_source(self.root)

        self.assertFalse(result["release_permitted"])

        self.assertEqual(
            result["findings"][0]["rule"],
            "github-token"
        )

        self.assertNotIn(token, str(result))

    def test_private_key_detected(self):

        self.file.write_text(
            "-----BEGIN " + "PRIVATE KEY-----"
        )

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )

    def test_aws_key_detected(self):

        self.file.write_text(
            "AK" + "IA" + "X" * 16
        )

        result = inspect_source(self.root)

        self.assertEqual(
            result["findings"][0]["rule"],
            "aws-access-key"
        )

    def test_hardcoded_password(self):

        self.file.write_text(
            "password = " + repr("fixture-only-12345")
        )

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )

    def test_environment_lookup(self):

        self.file.write_text(
            'password = os.environ["PASSWORD"]'
        )

        self.assertTrue(
            inspect_source(self.root)["release_permitted"]
        )

    def test_symlink_rejected(self):

        self.file.symlink_to("/etc/passwd")

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )

    def test_binary_file_rejected(self):

        self.file.write_bytes(b"\xff\xfe\x00")

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )

    def test_missing_scope_rejected(self):

        (self.root / "config").rmdir()

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )

    def test_oversized_file_rejected(self):

        self.file.write_bytes(
            b"x" * (2 * 1024 * 1024 + 1)
        )

        self.assertFalse(
            inspect_source(self.root)["release_permitted"]
        )


if __name__ == "__main__":
    unittest.main()
