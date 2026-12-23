# 공개 스킬 검색 API

`GET /api/v1/skills/` (URL name `skill-search`)은 회원가입과 보유 기술 등록에 사용할 스킬을 검색한다. 직군 목록과 같은 공개 읽기 전용 API다. 인증 헤더는 선택 사항이며 잘못되거나 만료된 JWT가 있어도 요청을 처리한다.

| 파라미터 | 기본값 | 조건 |
| --- | --- | --- |
| `q` | 빈 문자열 | 선택. 앞뒤 공백 제거 후 최대 100자. NUL 금지 |
| `limit` | 20 | 선택. 1~50의 정수 표기만 허용 |

검색어를 생략하거나 공백만 보내면 `data: []`를 반환한다. 결과가 없어도 HTTP 200이다. 검색어가 비어 있어도 `limit`을 검증한다.

## 응답

HTTP 200

```json
{
  "code": "SUCCESS",
  "message": null,
  "data": [{"id": 1, "slug": "python", "name": "Python", "category": "language", "roles": ["backend", "data", "ai"]}]
}
```

HTTP 400

```json
{
  "code": "VALIDATION_ERROR",
  "message": "입력값을 확인해 주세요.",
  "data": null,
  "details": {"limit": ["올바른 값을 입력해 주세요."]}
}
```

`details`에는 검증에 실패한 필드의 오류가 들어간다. 예시의 필드별 문구는 검증 규칙과 언어 설정에 따라 달라질 수 있다.

## 검색 순위

1. 이름 또는 슬러그 완전 일치
2. 별칭 완전 일치
3. 이름 또는 슬러그 접두어 일치
4. 별칭 접두어 일치
5. 이름 또는 슬러그 부분 일치
6. 별칭 부분 일치

대소문자를 구분하지 않으며 각 스킬에 가장 높은 순위를 적용한다. 같은 순위는 이름, ID 순서로 정렬한다. PostgreSQL에서 `concept`를 제외하고 별칭 배열을 원소별로 검색한 뒤 정렬 결과에 `LIMIT`을 적용한다.

## Frontend 연동

기존 `searchSkills(query, { signal })`이 공통 Axios Client를 통해 `/skills/`를 호출한다. Client에서 성공 Envelope의 `data` 배열을 추출한다. Axios를 쓸 때는 인코딩하지 않은 원문 문자열을 `params.q`로 넘긴다. URL을 직접 작성할 때는 `C++`를 `C%2B%2B`, `C#`을 `C%23`으로 인코딩한다. `.NET`은 그대로 전달할 수 있다.

## 실행과 검증

Python 3.12와 검증 전용 PostgreSQL을 사용한다. 검증 환경에 `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`를 설정한다. Docker 사용 시 별도의 네트워크와 컨테이너를 만들고, PostgreSQL 호스트 포트는 공개하지 않으며, 소스는 읽기 전용으로 마운트한다.

```sh
cd backend
python -m pip install -r requirements.txt
python manage.py migrate --noinput
python -m pytest -q -p no:cacheprovider apps/profiles/tests/test_skill_search_api.py
python -m pytest -q -p no:cacheprovider apps/profiles/tests/test_job_role_api.py
python -m pytest -q -p no:cacheprovider
ruff check --no-cache .
python manage.py spectacular --validate --file /tmp/wekey-skill-schema.yaml
python manage.py runserver 127.0.0.1:8000 --noreload
```

실행 중인 서버와 같은 환경에서 HTTP 응답과 OpenAPI 문서를 확인한다. 검색 결과의 내용은 검증 DB에 넣은 fixture에 따라 달라진다.

```sh
curl -i 'http://127.0.0.1:8000/api/v1/skills/?q=C%2B%2B'
curl -i 'http://127.0.0.1:8000/api/v1/skills/?limit=1.0'
curl -i 'http://127.0.0.1:8000/api/schema/'
curl -i 'http://127.0.0.1:8000/api/docs/'
```
