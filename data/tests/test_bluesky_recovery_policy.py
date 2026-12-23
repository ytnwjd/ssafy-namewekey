import unittest
from unittest.mock import Mock, patch

from pyflink.datastream.checkpoint_config import (
    ExternalizedCheckpointCleanup,
)

from consumer.run_bluesky_job import configure_recovery


class BlueskyRecoveryPolicyTests(unittest.TestCase):
    def test_checkpoint_retention_and_retry_policy(self):
        env = Mock()

        with patch(
            "pyflink.common.restart_strategy."
            "RestartStrategies.fixed_delay_restart"
        ) as restart:
            configure_recovery(env)

        restart.assert_called_once_with(12, 15_000)

        env.set_restart_strategy.assert_called_once_with(
            restart.return_value
        )

        checkpoint = env.get_checkpoint_config.return_value

        checkpoint.set_externalized_checkpoint_cleanup.assert_called_once_with(
            ExternalizedCheckpointCleanup.RETAIN_ON_CANCELLATION
        )

        checkpoint.set_tolerable_checkpoint_failure_number.assert_called_once_with(2)


if __name__ == "__main__":
    unittest.main()
