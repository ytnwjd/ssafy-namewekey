"""Regression tests for PyFlink 1.19.3 event-time assignment."""

import ast
import inspect
import unittest

from consumer.bluesky_windows import (
    attach_event_time,
    attach_windows,
)


class BlueskyWatermarkStrategyTest(unittest.TestCase):

    def test_idleness_precedes_timestamp_assigner(self):
        for function in (attach_event_time, attach_windows):

            with self.subTest(function=function.__name__):

                tree = ast.parse(
                    inspect.getsource(function)
                )

                strategies = [
                    node
                    for node in ast.walk(tree)
                    if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr
                    == "with_timestamp_assigner"
                ]

                self.assertEqual(len(strategies), 1)

                previous = strategies[0].func.value

                self.assertIsInstance(previous, ast.Call)
                self.assertIsInstance(
                    previous.func,
                    ast.Attribute,
                )

                self.assertEqual(
                    previous.func.attr,
                    "with_idleness",
                )


if __name__ == "__main__":
    unittest.main()
