"""채용 공고 공통 입력 계약의 단위 테스트."""

import unittest

from data.common.job_schema import (
    RAW_SCHEMA_VERSION,
    SUPPORTED_SOURCES,
    DATA_ORIGINS,
    RAW_CSV_COLUMNS,
    RAW_REQUIRED_FIELDS,
    RAW_ENVELOPE_FIELDS,
    JOB_ROLES,
    CAREER_TYPES,
    PROCESSING_STATUSES,
    validate_csv_header,
    validate_raw_payload,
)


class JobSchemaTests(unittest.TestCase):

    def setUp(self):
        self.payload = {
            field: ""
            for field in RAW_CSV_COLUMNS
        }

    def test_schema_version(self):
        self.assertEqual(RAW_SCHEMA_VERSION, 1)

    def test_raw_column_count(self):
        self.assertEqual(len(RAW_CSV_COLUMNS), 19)

        self.assertEqual(
            len(set(RAW_CSV_COLUMNS)),
            19,
        )

    def test_required_fields_exist(self):
        self.assertTrue(
            RAW_REQUIRED_FIELDS
            <= set(RAW_CSV_COLUMNS)
        )

    def test_valid_header(self):
        validate_csv_header(RAW_CSV_COLUMNS)

    def test_missing_header(self):
        with self.assertRaises(ValueError):
            validate_csv_header(None)

    def test_missing_column(self):
        with self.assertRaises(ValueError):
            validate_csv_header(
                RAW_CSV_COLUMNS[:-1]
            )

    def test_unexpected_column(self):
        with self.assertRaises(ValueError):
            validate_csv_header(
                RAW_CSV_COLUMNS + ("extra",)
            )

    def test_duplicate_column(self):
        with self.assertRaises(ValueError):
            validate_csv_header(
                RAW_CSV_COLUMNS + ("source",)
            )

    def test_wrong_column_order(self):
        with self.assertRaises(ValueError):
            validate_csv_header(
                tuple(reversed(RAW_CSV_COLUMNS))
            )

    def test_valid_payload(self):
        validate_raw_payload(self.payload)

    def test_missing_payload_field(self):
        del self.payload["source_id"]

        with self.assertRaises(ValueError):
            validate_raw_payload(self.payload)

    def test_unexpected_payload_field(self):
        self.payload["extra"] = "unexpected"

        with self.assertRaises(ValueError):
            validate_raw_payload(self.payload)

    def test_non_string_payload(self):
        self.payload["career_min"] = 1

        with self.assertRaises(TypeError):
            validate_raw_payload(self.payload)

    def test_null_payload_value(self):
        self.payload["posting_end_date"] = None

        with self.assertRaises(TypeError):
            validate_raw_payload(self.payload)

    def test_invalid_payload_container(self):
        with self.assertRaises(TypeError):
            validate_raw_payload([])

    def test_preserve_invalid_semantic_values(self):
        # 구조 검증은 의미 값을 변경하지 않는다.
        self.payload["source"] = "unknown"
        self.payload["source_id"] = ""
        self.payload["career_min"] = "-1"
        self.payload["posting_start_date"] = "invalid"
        self.payload["is_always_open"] = "maybe"

        validate_raw_payload(self.payload)

    def test_envelope_fields(self):
        self.assertEqual(
            len(RAW_ENVELOPE_FIELDS),
            13,
        )

        self.assertEqual(
            len(set(RAW_ENVELOPE_FIELDS)),
            13,
        )

        self.assertIn(
            "is_simulated_collection",
            RAW_ENVELOPE_FIELDS,
        )

    def test_service_job_roles(self):
        self.assertEqual(
            JOB_ROLES,
            {
                "backend",
                "frontend",
                "mobile",
                "data",
                "ai",
                "devops",
            },
        )

    def test_career_types(self):
        self.assertEqual(
            CAREER_TYPES,
            {"new", "experienced", "any"},
        )

    def test_processing_statuses(self):
        self.assertEqual(
            len(PROCESSING_STATUSES),
            8,
        )


    def test_supported_sources(self):

        self.assertEqual(
            SUPPORTED_SOURCES,
            frozenset({"wanted"}),
        )

        self.assertNotIn(
            "synthetic",
            SUPPORTED_SOURCES,
        )

    def test_supported_data_origins(self):

        self.assertEqual(
            DATA_ORIGINS,
            frozenset({"real"}),
        )

        self.assertNotIn(
            "synthetic",
            DATA_ORIGINS,
        )


if __name__ == "__main__":
    unittest.main()
