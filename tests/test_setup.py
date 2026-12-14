"""Check reproducible import and skill packages without an account."""

import os
import unittest
import urllib.error
from unittest.mock import patch
from zipfile import ZipFile

from scripts import import_manuals, publish_skill


class SetupTest(unittest.TestCase):
    def test_new_store_then_incremental_import(self):
        absent = urllib.error.HTTPError("https://example.org", 404, "absent", {}, None)
        operations = [absent, {"done": True}, {"name": "operations/load"}, {"done": True}]
        with (
            patch.object(import_manuals, "request", side_effect=operations) as request,
            patch.object(import_manuals.time, "sleep"),
        ):
            import_manuals.import_content("example-project", "manuals", "example-bucket")
        self.assertEqual(request.call_args_list[1].args[-1]["contentConfig"], "CONTENT_REQUIRED")
        body = request.call_args_list[2].args[-1]
        self.assertEqual(body["reconciliationMode"], "INCREMENTAL")
        self.assertEqual(body["gcsSource"]["inputUris"], ["gs://example-bucket/code_manuals/*"])
        self.assertEqual(request.call_args_list[-1].args[-1], "operations/load")

    def test_partial_import_fails(self):
        with (
            patch.object(
                import_manuals,
                "request",
                side_effect=[{}, {"done": True, "metadata": {"failureCount": "1"}}],
            ),
            self.assertRaises(RuntimeError),
        ):
            import_manuals.import_content("example-project", "manuals", "example-bucket")

    def test_skill_has_root_instructions(self):
        def inspect(command, check):
            self.assertTrue(check)
            with ZipFile(command[command.index("--payload") + 1]) as bundle:
                self.assertEqual(bundle.namelist(), ["SKILL.md"])
                self.assertIn(publish_skill.NAME, bundle.read("SKILL.md").decode())

        with (
            patch.dict(
                os.environ, PROJECT_ID="example-project", SKILL_REGISTRY_LOCATION="us-central1"
            ),
            patch.object(publish_skill.subprocess, "run", side_effect=inspect) as run,
        ):
            publish_skill.publish()
            run.assert_called_once()
