# 스킬 사전 동기화 실행 방법

Python 3.12 환경에서 Backend 의존성을 설치하고, 대상 PostgreSQL의 접속 정보를 설정한 뒤
프로젝트 루트에서 다음 명령을 실행한다.

```powershell
$env:PYTHONPATH = (Get-Location).Path
Set-Location backend
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py sync_skills --dry-run
python manage.py sync_skills
python manage.py sync_skills --path /path/to/skills.yaml
```

기본 입력은 `data/config/skills.yaml`이다. 실행 시 대상 DB에 접속해 슬러그로 기존 행을
찾는다. `--dry-run`은 동일한 검증과 변경 계획을 실행하며 DB 쓰기를 수행하지 않는다.
`--path`는 입력 파일을 바꾼다. 상대 경로는 명령 실행 디렉터리 기준이다.

스킬별로 CREATE, UPDATE, SKIP을 출력한다. YAML에서 빠진 기존 스킬은 보존하고 표준 오류에
MISSING을 출력한다. 요약은 YAML 스킬 수와 결과별 개수, dry-run 여부를 보여 준다.
검증 또는 DB 저장에 실패하면 ERROR와 비정상 종료 코드를 반환한다. DB 저장 실패 시
동기화 트랜잭션 전체가 롤백된다.

동기화 인수 테스트는 `backend/apps/profiles/tests/test_sync_skills.py`에 있고, PostgreSQL 접속 정보를
설정한 뒤 `backend`에서 `python -m pytest -q apps/profiles/tests/test_sync_skills.py`로 실행한다.
