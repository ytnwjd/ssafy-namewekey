"""Run from any directory with Python 3 and Docker Compose 2.24.4 or newer.

    python backend/tests/deployment/verify_skill_init.py

Compose 2.24.4 is required for the !override tag. Python assertions must be enabled.
Builds uniquely tagged images and removes its own Compose projects and images.
"""

import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[3]
PROJECT = f"wekey-si001-{uuid4().hex[:12]}"
BACKEND = f"{PROJECT}-backend"
WEB = f"{PROJECT}-web"
EMAIL = "skill-init@example.test"
ADMIN = "skill-init-admin@example.test"
PASSWORD = "skill-init-fixture-1234"
DICTIONARY_FILES = ("data/common/skill_dictionary.py", "data/config/skills.yaml")
MIN_COMPOSE_VERSION = (2, 24, 4)


def docker(*args, check=True, timeout=900):
    return subprocess.run(
        ["docker", *args], cwd=ROOT, check=check, timeout=timeout,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
    )


def output(*args, timeout=900):
    result = docker(*args, check=False, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"docker {' '.join(args)}\n{result.stdout}")
    return result.stdout.strip()


def require_compose():
    requirement = "Docker Compose 2.24.4 or newer is required for !override"
    try:
        version = output("compose", "version", "--short", timeout=30)
    except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"{requirement}. Could not query the installed version: {exc}") from exc
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-desktop\.\d+)?(?:\+[\w.-]+)?", version)
    if match is None or tuple(map(int, match.groups())) < MIN_COMPOSE_VERSION:
        raise SystemExit(f"{requirement}. Found {version!r}.")


def compose(project, env, override):
    return ("compose", "--env-file", str(env), "-p", project,
            "-f", "docker-compose.yml", "-f", str(override))


def django(compose_args, code):
    return output(*compose_args, "exec", "-T", "backend", "python", "manage.py", "shell",
                  "-c", "if not __debug__: raise RuntimeError('Python assertions are disabled')\n"
                  + code)


def request(base, path, status=200, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode() if body is not None else None
    try:
        response = urlopen(Request(f"{base}/api/v1/{path}", data, headers), timeout=5)
    except HTTPError as exc:
        response = exc
    with response:
        payload = json.load(response)
        assert response.status == status, (path, response.status, payload.get("code"))
    if status < 400:
        assert payload["code"] == "SUCCESS", (path, payload.get("code"))
    print(f"HTTP {status} {path} {payload['code']}", flush=True)
    return payload


def verify_image():
    script = """
import hashlib, json
from pathlib import Path
from data.common import skill_dictionary

root = Path('/app')
loader = Path(skill_dictionary.__file__)
path = skill_dictionary.DEFAULT_PATH
if not __debug__:
    raise RuntimeError('Python assertions are disabled')
assert loader == root / 'data/common/skill_dictionary.py', loader
assert path == root / 'data/config/skills.yaml' and path.is_file(), path
assert {p for p in (root / 'data').rglob('*') if p.is_file()} == {loader, path}
excluded = {'.git', '.aws', '.ssh', 'node_modules', '.venv', 'venv',
            '__pycache__', '.pytest_cache', '.ruff_cache', 'htmlcov', 'test-results'}
for file in root.rglob('*'):
    assert file.name not in excluded and not file.name.startswith('.env'), file
    assert file.suffix not in {'.pem', '.key', '.p12', '.pfx'}, file
print(json.dumps([len(skill_dictionary.load_dictionary(path)),
                  [hashlib.sha256(p.read_bytes()).hexdigest() for p in (loader, path)]]))
"""
    count, hashes = json.loads(output("run", "--rm", "--pull=never", BACKEND,
                                      "python", "-c", script))
    assert hashes == [hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
                      for p in DICTIONARY_FILES], hashes
    # The image's validated count also describes the source once both hashes match.
    assert count > 0, "The source skill dictionary is empty"
    print(f"Image dictionary: {count} entries, SHA256 {hashes}", flush=True)
    return count


def init_logs(args, count, *, first):
    logs = output(*args, "logs", "--no-color", "backend-init")
    print(logs, flush=True)
    migrate = "Applying " if first else "No migrations to apply"
    created, skipped = (count, 0) if first else (0, count)
    summary = f"SUMMARY total={count} CREATE={created} UPDATE=0 SKIP={skipped} MISSING=0"
    assert logs.index(migrate) < logs.index(summary) < logs.index("to '/app/staticfiles'"), logs
    containers = json.loads(output(*args, "ps", "-a", "--format", "json", "backend-init"))
    if isinstance(containers, list):
        containers = containers[0]
    assert containers["State"] == "exited" and containers["ExitCode"] == 0, containers


def verify_api(args):
    port = output(*args, "port", "web", "80").rsplit(":", 1)[1]
    base = f"http://127.0.0.1:{port}"
    for attempt in range(30):
        try:
            classes = request(base, "classes/")["data"]
            break
        except (URLError, AssertionError, ValueError):
            if attempt == 29:
                raise
            time.sleep(1)
    roles = request(base, "job-roles/")["data"]
    assert len(classes) == 1 and len(roles) == 6, (classes, roles)
    role = next(row["slug"] for row in roles if row["slug"] == "backend")
    for query, slug in (("Python", "python"), ("파이썬", "python"),
                        ("C++", "cpp"), ("C#", "csharp")):
        skills = request(base, f"skills/?{urlencode({'q': query})}")["data"]
        assert slug in {row["slug"] for row in skills}, (query, skills)
        if slug == "python":
            python_slug = next(row["slug"] for row in skills if row["slug"] == slug)

    signup = request(base, "auth/signup/", 201, {
        "email": EMAIL, "password": PASSWORD, "name": "스킬 검증",
        "class_id": classes[0]["id"], "terms_agreed": True,
        "desired_roles": [role], "skills": [{"skill_slug": python_slug, "level": 2}],
    })["data"]
    assert signup["status"] == "pending", signup
    django(args, "from apps.accounts.models import User; "
           f"User.objects.create_superuser({ADMIN!r}, {PASSWORD!r}, name='Verifier')")
    login = {"email": EMAIL, "password": PASSWORD}
    pending = request(base, "auth/login/", body=login)["data"]
    assert pending["user"]["status"] == "pending"
    denied = request(base, "admin/signup-requests/", 403, token=pending["access"])
    assert denied["code"] == "ACCOUNT_NOT_APPROVED"
    admin = request(base, "auth/login/", body={"email": ADMIN, "password": PASSWORD})
    request(base, f"admin/signup-requests/{signup['id']}/decision/",
            body={"decision": "approve"}, token=admin["data"]["access"])
    user = request(base, "auth/login/", body=login)["data"]
    assert user["user"]["status"] == "approved"
    assert user["access"].count(".") == 2
    request(base, "users/me/", token=user["access"])


def snapshot(args, count):
    result = django(args, f"""
from django.core import serializers
from apps.accounts.models import User
from apps.profiles.models import Skill, UserDesiredRole, UserSkill

skills = Skill.objects.order_by('id')
assert skills.count() == skills.values('slug').distinct().count() == {count}
user = User.objects.get(email={EMAIL!r})
roles = UserDesiredRole.objects.filter(user=user)
user_skills = UserSkill.objects.filter(user=user)
assert list(roles.values_list('job_role__slug', 'priority')) == [('backend', 1)]
assert list(user_skills.values_list('skill__slug', 'level')) == [('python', 2)]
print(serializers.serialize('json', [*skills, user, *roles, *user_skills]))
""")
    return json.loads(result.splitlines()[-1])


def verify_failure(args):
    result = docker(*args, "up", "-d", "--no-build", "--pull", "never", "backend", check=False)
    print(result.stdout, flush=True)
    assert result.returncode != 0, result.stdout
    logs = output(*args, "logs", "--no-color", "backend-init")
    print(logs, flush=True)
    assert "Applying " in logs and "CommandError: ERROR:" in logs, logs
    assert "to '/app/staticfiles'" not in logs and "SUMMARY" not in logs, logs
    init = output(*args, "ps", "-a", "-q", "backend-init")
    backend = output(*args, "ps", "-q", "backend")
    assert output("inspect", "--format", "{{.State.ExitCode}}", init) == "1"
    assert not backend, backend
    result = output(*args, "exec", "-T", "postgres", "psql", "-U", "wekey", "-d", "wekey",
                    "-Atc", "select count(*) from skill")
    assert result == "0", result
    print("Failed sync: init exit 1, backend stopped, 0 skill rows", flush=True)


def remove_image(image):
    tag = f"{image}:latest"
    if output("image", "ls", "--filter", f"reference={tag}", "--quiet", timeout=60):
        output("image", "rm", tag, timeout=60)


def cleanup(projects):
    errors = []
    for project, args in projects:
        try:
            output(*args, "down", "--volumes", "--remove-orphans", timeout=60)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Compose project {project}: {exc}")
    for image in (BACKEND, WEB):
        try:
            remove_image(image)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            errors.append(f"Image {image}:latest: {exc}")
    return errors


def main():
    if not __debug__:
        raise SystemExit("Python assertions are required. Remove -O or unset PYTHONOPTIMIZE.")
    require_compose()
    with tempfile.TemporaryDirectory(prefix=PROJECT) as tmp:
        tmp = Path(tmp)
        env = tmp / "fixture.env"
        env.write_text(
            "POSTGRES_DB=wekey\nPOSTGRES_USER=wekey\nPOSTGRES_PASSWORD=skill-init-fixture\n"
            "SECRET_KEY=skill-init-fixture-0123456789abcdef\n"
            "ALLOWED_HOSTS=localhost,127.0.0.1\nCOOKIE_SECURE=false\n",
            encoding="utf-8",
        )
        override = tmp / "compose.yml"
        env_path = json.dumps(env.as_posix())
        config = f"""services:
  backend:
    image: {BACKEND}
    env_file: !override [{env_path}]
  backend-init:
    image: {BACKEND}
    env_file: !override [{env_path}]
  web:
    image: {WEB}
    ports: !override ['127.0.0.1::80']
"""
        override.write_text(config, encoding="utf-8")
        invalid = tmp / "invalid.yaml"
        invalid.write_text("skills: [\n", encoding="utf-8")
        broken_override = tmp / "broken.yml"
        broken_override.write_text(config.replace(
            "  web:\n",
            f"    volumes:\n      - type: bind\n        source: {json.dumps(invalid.as_posix())}\n"
            "        target: /app/data/config/skills.yaml\n        read_only: true\n  web:\n",
        ), encoding="utf-8")
        normal = compose(PROJECT, env, override)
        broken_project = f"{PROJECT}-broken"
        broken = compose(broken_project, env, broken_override)
        output(*normal, "config", "--quiet")
        output(*broken, "config", "--quiet")
        try:
            print(output(*normal, "build", "backend", "web"), flush=True)
            count = verify_image()
            print(output(*normal, "up", "-d", "--no-build", "--pull", "never"), flush=True)
            init_logs(normal, count, first=True)
            verify_api(normal)
            before = snapshot(normal, count)
            output(*normal, "up", "--no-deps", "--force-recreate", "--no-build", "--pull",
                   "never", "--exit-code-from", "backend-init", "backend-init")
            init_logs(normal, count, first=False)
            assert snapshot(normal, count) == before
            print("Skill, user, and relation snapshots match after rerun", flush=True)
            verify_failure(broken)
        finally:
            test_failed = sys.exc_info()[0] is not None
            errors = cleanup(((broken_project, broken), (PROJECT, normal)))
            if errors:
                message = "Cleanup failed:\n" + "\n".join(errors)
                if not test_failed:
                    raise RuntimeError(message)
                print(message, file=sys.stderr, flush=True)
    print("PASS: deployment skill initialization", flush=True)


if __name__ == "__main__":
    main()
