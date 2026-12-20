"""채용 공고 CSV 파일의 구조를 검증하고 원본 레코드를 반환한다.

공고 데이터의 의미 검증과 타입 변환은 수행하지 않는다.
파일 전체의 구조 검증이 성공한 경우에만 결과를 반환한다.
"""

import csv

from dataclasses import dataclass
from pathlib import Path

from data.common.job_schema import (
    RAW_CSV_COLUMNS,
    validate_csv_header,
    validate_raw_payload,
)


# 1. CSV Source 전용 예외
class CsvSourceError(ValueError):
    """CSV 파일의 인코딩 또는 구조가 잘못된 경우 발생한다."""


# 2. 원본 레코드 구조
@dataclass(frozen=True)
class CsvRecord:
    """원본 CSV의 논리적 레코드 번호와 Payload를 관리한다."""

    input_row_number: int
    payload: dict[str, str]


# 3. CSV 파일 읽기
def read_csv_records(
    path: str | Path,
) -> list[CsvRecord]:
    """CSV 파일 전체를 검증한 뒤 원본 레코드를 반환한다.

    input_row_number는 헤더를 제외한 1부터 시작하는
    논리적 CSV 레코드 번호다.

    본문에 줄바꿈이 포함되어 있어도 하나의 레코드로 처리한다.
    """

    path = Path(path)

    records = []

    try:

        with path.open(
            mode="r",
            encoding="utf-8-sig",
            newline="",
        ) as file:

            reader = csv.reader(
                file,
                strict=True,
            )

            # 3-1. CSV 헤더 검증
            header = next(reader, None)

            validate_csv_header(header)

            # 3-2. 논리적 레코드 단위 파싱
            for row_number, values in enumerate(
                reader,
                start=1,
            ):

                # 컬럼 개수 검증
                if len(values) != len(RAW_CSV_COLUMNS):

                    raise CsvSourceError(
                        f"Invalid column count: "
                        f"file={path.name}, "
                        f"record={row_number}, "
                        f"physical_line={reader.line_num}, "
                        f"expected={len(RAW_CSV_COLUMNS)}, "
                        f"actual={len(values)}"
                    )

                # 3-3. 원본 문자열을 그대로 Payload에 저장
                payload = dict(
                    zip(RAW_CSV_COLUMNS, values)
                )

                validate_raw_payload(payload)

                records.append(
                    CsvRecord(
                        input_row_number=row_number,
                        payload=payload,
                    )
                )

    except CsvSourceError:
        raise

    except UnicodeError as error:

        raise CsvSourceError(
            f"Invalid UTF-8 encoding: {path.name}"
        ) from error

    except csv.Error as error:

        raise CsvSourceError(
            f"Invalid CSV syntax: {path.name}: {error}"
        ) from error

    except (ValueError, TypeError) as error:

        raise CsvSourceError(
            f"Invalid CSV structure: {path.name}: {error}"
        ) from error

    except OSError as error:

        raise CsvSourceError(
            f"Unable to read CSV file: {path.name}: {error}"
        ) from error

    # 4. 데이터가 없는 파일은 수집 실패 처리
    if not records:

        raise CsvSourceError(
            f"CSV contains no records: {path.name}"
        )

    return records
