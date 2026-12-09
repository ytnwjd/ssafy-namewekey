import os
import xml.etree.ElementTree as ET

import requests


WORK24_LIST_URL = (
    "https://www.work24.go.kr/cm/openApi/call/wk/"
    "callOpenApiSvcInfo210L01.do"
)


def parse_jobs(xml_data):
    """고용24 XML 응답을 파싱한다."""

    root = ET.fromstring(xml_data)

    error = root.find(".//error")

    if error is not None:
        raise RuntimeError(
            f"Work24 API error: {error.text}"
        )

    if root.tag != "wantedRoot":
        raise ValueError(
            f"Unexpected XML root: {root.tag}"
        )

    jobs = []

    for wanted in root.findall("wanted"):

        job = {
            field.tag: field.text
            for field in wanted
        }

        if not job.get("wantedAuthNo"):
            raise ValueError("Missing wantedAuthNo")

        jobs.append(job)

    return jobs


def collect_jobs(page=1, display=100):
    """고용24 API에서 채용 공고를 수집한다."""

    api_key = os.environ.get("WORK24_API_KEY")

    if not api_key:
        raise RuntimeError("WORK24_API_KEY is required")

    params = {
        "authKey": api_key,
        "callTp": "L",
        "returnType": "XML",
        "startPage": page,
        "display": display,
    }

    try:
        response = requests.get(
            WORK24_LIST_URL,
            params=params,
            timeout=30,
        )

    except requests.RequestException:
        raise RuntimeError(
            "Work24 API request failed"
        ) from None

    if response.status_code != 200:
        raise RuntimeError(
            f"Work24 HTTP error: {response.status_code}"
        )

    return parse_jobs(response.content)
