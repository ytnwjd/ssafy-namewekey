import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from consumer.bluesky_submit import submission_command, submit


class BlueskySubmitTests(unittest.TestCase):
    def test_fresh_submission(self):
        with tempfile.TemporaryDirectory() as directory:
            command = submission_command(Path(directory))
            self.assertNotIn("-s", command)
            self.assertIn("-d", command)

    def test_retained_checkpoint_requires_explicit_restore(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checkpoint = root / "job-id" / "chk-1"
            checkpoint.mkdir(parents=True)
            (checkpoint / "_metadata").touch()

            with self.assertRaisesRegex(RuntimeError, "Retained checkpoints"):
                submission_command(root)

            command = submission_command(root, str(checkpoint))
            self.assertEqual(command[command.index("-s") + 1], checkpoint.as_uri())

    def test_restore_outside_volume_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):
                submission_command(Path(directory), "/missing")

    @patch("consumer.bluesky_submit.subprocess.run")
    @patch("consumer.bluesky_submit.get_json")
    def test_active_job_skips_duplicate_without_waiting_for_slots(self, get_json, run):
        get_json.return_value = {
            "jobs": [{"name": "bluesky trends", "state": "RUNNING"}]
        }
        submit()
        get_json.assert_called_once_with("/jobs/overview")
        run.assert_not_called()

    @patch("consumer.bluesky_submit.subprocess.run")
    @patch("consumer.bluesky_submit.get_json")
    def test_restore_refuses_when_job_is_active(self, get_json, run):
        get_json.return_value = {
            "jobs": [{"name": "bluesky trends", "state": "RUNNING"}]
        }
        with self.assertRaises(RuntimeError):
            submit("/opt/flink/checkpoints/job/chk-1")
        run.assert_not_called()

    @patch("consumer.bluesky_submit.subprocess.run")
    @patch("consumer.bluesky_submit.submission_command", return_value=["flink"])
    @patch("consumer.bluesky_submit.get_json")
    def test_waits_for_slots_and_rechecks_jobs(self, get_json, command, run):
        get_json.side_effect = [
            {"jobs": []}, {"slots-available": 3}, {"jobs": []}
        ]
        submit()
        command.assert_called_once()
        run.assert_called_once_with(["flink"], check=True)


if __name__ == "__main__":
    unittest.main()
