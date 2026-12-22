import unittest

from consumer.bluesky_es_document import build_document


class BlueskyESDocumentTests(unittest.TestCase):
    def test_same_window_same_id(self):
        first = build_document("101", "1h", 0, 3)
        updated = build_document("101", "1h", 0, 7)

        self.assertEqual(first[0], updated[0])
        self.assertEqual(first[1], updated[1])
        self.assertEqual(updated[2]["mention_count"], 7)

    def test_different_window_or_skill(self):
        first = build_document("101", "1h", 0, 3)
        other_skill = build_document("102", "1h", 0, 3)
        other_window = build_document("101", "24h", 0, 3)

        self.assertNotEqual(first[1], other_skill[1])
        self.assertNotEqual(first[1], other_window[1])

    def test_utc_dates(self):
        index, _, document = build_document("101", "1h", 0, 3)

        self.assertEqual(index, "tech-mentions-1970.01.01")
        self.assertEqual(document["window_start"], "1970-01-01T00:00:00.000Z")
        self.assertEqual(document["window_end"], "1970-01-01T01:00:00.000Z")

    def test_invalid_count(self):
        with self.assertRaises(ValueError):
            build_document("101", "1h", 0, -1)

        with self.assertRaises(ValueError):
            build_document("101", "1h", 0, True)

    def test_invalid_window(self):
        with self.assertRaises(ValueError):
            build_document("101", "1h", 1, 3)


if __name__ == "__main__":
    unittest.main()
