"""Resolve public repository primary language by verified numeric ID."""
import os
import re
import sqlite3
import time
from pathlib import Path

BATCH_SIZE = 100
SUCCESS_TTL = 7 * 86400
NEGATIVE_TTL = 86400
MAX_REQUESTS = 200
MIN_REMAINING = 100
NAME = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$")


def request_batch(batch, session, token):
    """Return per-ID determinate results; omit transient failures."""
    fields, definitions, variables = [], [], {}
    for i, (_, name) in enumerate(batch):
        owner, repo = name.split("/")
        definitions += [f"$o{i}:String!", f"$n{i}:String!"]
        variables.update({f"o{i}": owner, f"n{i}": repo})
        fields.append(f"r{i}:repository(owner:$o{i},name:$n{i})"
                      "{databaseId isPrivate primaryLanguage{name}}")
    query = ("query(" + ",".join(definitions) + "){" + " ".join(fields)
             + " rateLimit{cost remaining}}")
    # Never log the HTTP request, headers, GraphQL error message or token.
    try:
        response = session.post(
            "https://api.github.com/graphql",
            json={"query": query, "variables": variables},
            headers={"Authorization": "Bearer " + token},
            timeout=(10, 60), verify=True, allow_redirects=False,
        )
        if response.status_code in (401, 403, 429):
            return {}, True, False
        if response.status_code >= 500:
            return {}, False, True
        if response.status_code != 200:
            return {}, True, False
        body = response.json()
    except (OSError, ValueError):
        return {}, False, True

    if not isinstance(body, dict):
        return {}, True, False
    data = body.get("data") or {}
    errors = body.get("errors") or []
    errors_by_alias = {}
    for err in errors:
        path = err.get("path") or []
        kind = err.get("type") or err.get("extensions", {}).get("type")
        if kind in {"RATE_LIMITED", "FORBIDDEN", "UNAUTHORIZED"}:
            return {}, True, False
        if not path:
            return {}, True, False
        errors_by_alias.setdefault(path[0], []).append(kind)
    results = {}
    for i, (rid, _) in enumerate(batch):
        alias = f"r{i}"
        repo = data.get(alias)
        issues = errors_by_alias.get(alias, [])
        if issues:
            if repo is None and all(k == "NOT_FOUND" for k in issues):
                results[rid] = (None, "not_found")
            continue
        if not isinstance(repo, dict):
            continue
        if repo.get("isPrivate") is not False:
            results[rid] = (None, "unverified")
        elif repo.get("databaseId") != rid:
            results[rid] = (None, "id_mismatch")
        else:
            primary = repo.get("primaryLanguage")
            language = primary.get("name") if isinstance(primary, dict) else None
            language = language.strip() if isinstance(language, str) else None
            results[rid] = (language or None, "known" if language else "no_language")
    remaining = (data.get("rateLimit") or {}).get("remaining")
    stop = not isinstance(remaining, int) or remaining < MIN_REMAINING
    return results, stop, False


def resolve(candidates, *, cache_path=None, token=None, session=None,
            max_requests=MAX_REQUESTS, pause=2, clock=time.time, sleep=time.sleep):
    """Candidates ordered by activity, as (repository ID, name). Cache is local to worker.

    Returns (known-language mapping, diagnostic counters). Explicit negatives replace
    old data; transient failures preserve previously confirmed entries.
    """
    path = Path(cache_path or os.getenv("GH_METADATA_CACHE", "/opt/gh-metadata/cache.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    token = os.getenv("GHARCHIVE_GITHUB_TOKEN", "") if token is None else token
    candidates = dict((int(rid), name) for rid, name in candidates)
    now = int(clock())
    stats = dict(repositories=len(candidates), requests=0, cache_hits=0,
                 stale_used=0, rate_stopped=False, unresolved=0, known=0)
    labels = {}
    stale = {}
    pending = []
    with sqlite3.connect(path, timeout=30) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS metadata (
            rid INTEGER PRIMARY KEY, name TEXT NOT NULL, language TEXT,
            status TEXT NOT NULL, expires INTEGER NOT NULL)""")
        for rid, name in candidates.items():
            cached = db.execute(
                "SELECT name, language, status, expires FROM metadata WHERE rid=?", (rid,)
            ).fetchone()
            if cached and cached[0] == name and cached[3] > now:
                stats["cache_hits"] += 1
                if cached[2] == "known":
                    labels[rid] = cached[1]
                continue
            if cached and cached[0] == name and cached[2] == "known":
                stale[rid] = cached[1]
            if isinstance(name, str) and NAME.fullmatch(name) and name.split("/")[1] not in (".", ".."):
                pending.append((rid, name))
        owns_session = session is None and bool(token) and bool(pending)
        if owns_session:
            import requests
            session = requests.Session()
        resolved = set()
        stop = False
        try:
            if token and session is not None:
                for offset in range(0, len(pending), BATCH_SIZE):
                    if stop or stats["requests"] >= max_requests:
                        break
                    batch = pending[offset:offset + BATCH_SIZE]
                    for attempt in range(2):
                        if stats["requests"] >= max_requests:
                            break
                        if stats["requests"]:
                            sleep(pause if attempt == 0 else max(5, pause))
                        stats["requests"] += 1
                        results, stop, retry = request_batch(batch, session, token)
                        stats["rate_stopped"] |= stop
                        if not retry or stop:
                            break
                    for rid, (language, status) in results.items():
                        resolved.add(rid)
                        ttl = SUCCESS_TTL if status == "known" else NEGATIVE_TTL
                        db.execute(
                            "INSERT OR REPLACE INTO metadata VALUES(?,?,?,?,?)",
                            (rid, candidates[rid], language, status, int(clock()) + ttl),
                        )
                        if language:
                            labels[rid] = language
                    db.commit()
                    if (offset // BATCH_SIZE + 1) % 10 == 0:
                        print("GH_METADATA_PROGRESS", min(offset+BATCH_SIZE, len(pending)),
                              "/", len(pending), "requests", stats["requests"], flush=True)
        finally:
            if owns_session:
                session.close()
        for rid, language in stale.items():
            if rid not in resolved:
                labels[rid] = language
                stats["stale_used"] += 1
        stats["confirmed"] = stats["cache_hits"] + len(resolved)
        stats["known"] = len(labels)
        stats["unresolved"] = len(candidates) - stats["known"]
    return labels, stats
