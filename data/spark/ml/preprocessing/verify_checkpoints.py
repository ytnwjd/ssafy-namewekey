"""
기존 Colab 체크포인트의 SHA256 무결성을 검증한다.

1. 프로젝트 루트와 로컬 Workspace 경로를 설정한다.
2. 필수 체크포인트의 존재 여부를 확인한다.
3. 기존 SHA256과 현재 파일의 SHA256을 비교한다.
4. 검증 결과를 출력한다.
"""

import hashlib
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[4]

WORKSPACE = PROJECT_ROOT / ".ml_workspace"


EXPECTED_HASHES = {
    "config/skills_aa2613ad9e48.yaml":
        "aa2613ad9e48cf5966ed7c5149a34fcf35b4556c756896ab04e5cbdab4d0cb0d",

    "datasets/raw/master_merged_v5.json":
        "dc7cc15b1ee80dbf5f959095ee78aad0e8dd39d5156cf694e60591aa1bd9a58f",

    "datasets/splits/preparation_v004/split_group_manifest_v004.csv":
        "42b30509f596d4e29070e34c3b7082cb0fe9bb9d60addde949c670a2dc8255cd",

    "datasets/splits/preparation_v004/split_group_summary_v004.csv":
        "b0ef55eb4f7ae12d7b5270a5471c41a6b9eb569f4d4ffe9aa9875fa446021a27",

    "datasets/splits/preparation_v004/grouped_candidates_v004.jsonl":
        "5a740551808a055ecbbdd00b66dc905868b679414fa24112f150fd80411da153",

    "datasets/splits/provisional_v004/train.jsonl":
        "74e51b46bd42fe5c5b2d3585b5c75caaabba743f4e8663bf649fb1b1ab1a531e",

    "datasets/splits/provisional_v004/validation.jsonl":
        "8abb6ad450c09155b2b02a0ea504044dfeecc2aa243b2a55244b153fbffdd36c",

    "datasets/splits/provisional_v004/test.jsonl":
        "9425fa3cd55cc44621413841cb27192178ac8268680e40bd75d8c099750fee7f",

    "datasets/splits/provisional_v004/split_manifest_v004.csv":
        "146af1cde95dc2430400d5f952e93e2b91df4f1d68ea3645a2e81de25f536527",

    "datasets/splits/provisional_v004/split_summary_v004.json":
        "c4df54e9382653e27963671c13de1161308d7c1d8189d8d1afe3373133b44dd6",

    "datasets/processed/evaluation_review_v004/evaluation_reference_v004.csv":
        "57c7efe33fccc817d455687e230a617a19bc78b352b4efaaac3e64a1addc3dfb",

    "datasets/processed/evaluation_review_v004/validation_blind_review_v004.jsonl":
        "65778a49597dc3aecde66bea5172cab068c6a583f553290fc426ca50d4321f95",

    "datasets/processed/evaluation_review_v004/test_blind_review_v004.jsonl":
        "e4d05a6af94c12592891069015c83388bb18c1947861235ee4bc85e495f5d3d5",
}


def calculate_sha256(file_path):
    """파일의 SHA256 해시를 계산한다."""

    digest = hashlib.sha256()

    with file_path.open("rb") as file:

        for chunk in iter(
            lambda: file.read(1024 * 1024),
            b""
        ):
            digest.update(chunk)

    return digest.hexdigest()


def verify_checkpoints():
    """체크포인트별 무결성을 검증한다."""

    results = []

    for relative_path, expected_hash in EXPECTED_HASHES.items():

        file_path = WORKSPACE / relative_path

        if not file_path.is_file():

            status = "MISSING"

        else:

            actual_hash = calculate_sha256(file_path)

            status = (
                "PASS"
                if actual_hash == expected_hash
                else "HASH_MISMATCH"
            )

        results.append((relative_path, status))

        print(f"[{status}] {relative_path}")

        if status == "HASH_MISMATCH":

            print(f"  Expected: {expected_hash}")
            print(f"  Actual:   {actual_hash}")

    return results


def main():

    print("===== CHECKPOINT INTEGRITY =====")
    print("Project Root:", PROJECT_ROOT)
    print("Workspace:", WORKSPACE)

    if not WORKSPACE.is_dir():
        raise SystemExit("Workspace not found")

    results = verify_checkpoints()

    passed = sum(
        status == "PASS"
        for _, status in results
    )

    failed = len(results) - passed

    print("\n===== SUMMARY =====")
    print("Total:", len(results))
    print("Passed:", passed)
    print("Failed:", failed)

    if failed:
        raise SystemExit("Checkpoint Integrity: FAIL")

    print("Checkpoint Integrity: PASS")
    print("STEP 08-1: PASS")


if __name__ == "__main__":
    main()
