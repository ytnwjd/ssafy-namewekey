"""CSV Source의 구조 검증 및 원본 보존 단위 테스트."""

import csv
import tempfile
import unittest

from pathlib import Path

from data.common.job_schema import RAW_CSV_COLUMNS

from data.collector.sources.csv_source import (
    CsvSourceError,
    read_csv_records,
)


class CsvSourceTests(unittest.TestCase):

    def setUp(self):

        self.temp_dir = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp_dir.cleanup)

        self.path = (
            Path(self.temp_dir.name) / "jobs.csv"
        )

        self.payload = {
            field: ""
            for field in RAW_CSV_COLUMNS
        }

        self.payload.update({
            "source": "synthetic",
            "source_id": "SYN-TEST-001",
            "title": "백엔드 개발자",
            "raw_text": "Python, Kafka\nSpark 활용",
        })


    def write_csv(
        self,
        rows,
        columns=RAW_CSV_COLUMNS,
        encoding="utf-8",
    ):

        with self.path.open(
            "w",
            encoding=encoding,
            newline="",
        ) as file:

            writer = csv.writer(file)

            writer.writerow(columns)

            writer.writerows(rows)


    def values(self):

        return [
            self.payload[field]
            for field in RAW_CSV_COLUMNS
        ]


    def test_valid_csv(self):

        self.write_csv([self.values()])

        records = read_csv_records(self.path)

        self.assertEqual(len(records), 1)

        self.assertEqual(
            records[0].payload,
            self.payload,
        )


    def test_utf8_bom(self):

        self.write_csv(
            [self.values()],
            encoding="utf-8-sig",
        )

        records = read_csv_records(self.path)

        self.assertEqual(
            records[0].payload,
            self.payload,
        )


    def test_multiline_body_and_logical_row_number(self):

        self.write_csv([
            self.values(),
            self.values(),
        ])

        records = read_csv_records(self.path)

        self.assertEqual(len(records), 2)

        self.assertEqual(
            [record.input_row_number for record in records],
            [1, 2],
        )

        self.assertEqual(
            records[0].payload["raw_text"],
            "Python, Kafka\nSpark 활용",
        )


    def test_quotes_preserved(self):

        self.payload["raw_text"] = (
            'Python의 "활용 경험" 필요'
        )

        self.write_csv([self.values()])

        records = read_csv_records(self.path)

        self.assertEqual(
            records[0].payload,
            self.payload,
        )


    def test_whitespace_preserved(self):

        self.payload["title"] = "  개발자  "

        self.write_csv([self.values()])

        records = read_csv_records(self.path)

        self.assertEqual(
            records[0].payload["title"],
            "  개발자  ",
        )


    def test_invalid_semantic_values_preserved(self):

        self.payload.update({
            "source": "unknown",
            "source_id": "",
            "career_min": "-1",
            "posting_start_date": "invalid",
            "is_always_open": "maybe",
        })

        self.write_csv([self.values()])

        records = read_csv_records(self.path)

        self.assertEqual(
            records[0].payload,
            self.payload,
        )


    def test_duplicate_identity_preserved(self):

        self.write_csv([
            self.values(),
            self.values(),
        ])

        records = read_csv_records(self.path)

        self.assertEqual(len(records), 2)


    def test_utf16_rejected(self):

        self.write_csv(
            [self.values()],
            encoding="utf-16",
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_missing_header(self):

        self.path.write_text(
            "",
            encoding="utf-8",
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_missing_column(self):

        self.write_csv(
            [self.values()[:-1]],
            columns=RAW_CSV_COLUMNS[:-1],
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_wrong_column_order(self):

        self.write_csv(
            [self.values()],
            columns=tuple(reversed(RAW_CSV_COLUMNS)),
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_duplicate_header(self):

        self.write_csv(
            [self.values() + ["duplicate"]],
            columns=RAW_CSV_COLUMNS + ("source",),
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_short_row(self):

        self.write_csv([
            self.values()[:-1],
        ])

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_long_row(self):

        self.write_csv([
            self.values() + ["extra"],
        ])

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_unclosed_quote(self):

        self.path.write_text(
            ",".join(RAW_CSV_COLUMNS)
            + '\n"unclosed',
            encoding="utf-8",
        )

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_header_only(self):

        self.write_csv([])

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_missing_file(self):

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_blank_record(self):

        self.write_csv([
            self.values(),
            [],
        ])

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


    def test_partial_file_rejected(self):

        self.write_csv([
            self.values(),
            self.values()[:-1],
        ])

        with self.assertRaises(CsvSourceError):
            read_csv_records(self.path)


if __name__ == "__main__":
    unittest.main()
