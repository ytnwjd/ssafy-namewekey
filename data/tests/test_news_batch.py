"""producer/news_batch.py · airflow/dags/news_collect_dag.py 테스트 (Kafka · HDFS 없이)."""

import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from common import message
from producer import news_batch
from producer.kafka_client import KafkaUnavailableError, NewsProducer
from tests.test_producer import TOPIC, FakeProducer, _article, _stats

RUN_AT = datetime(2026, 12, 21, 1, 30, tzinfo=timezone.utc)  # 한국 시간 10:30
SETTINGS = SimpleNamespace(kafka_bootstrap_servers="kafka:29092", kafka_topic_news=TOPIC)


class FakeHdfs(dict):
    """경로 -> 내용. write는 임시 경로에, rename이 최종 경로로 옮긴다 (대상이 있으면 False).

    fail_write: 쓰다가 끊김 (잘린 내용을 임시 경로에 남기고 예외), fail_rename: rename 오류.
    """

    def __init__(self, *args, fail_write=False, fail_rename=False):
        super().__init__(*args)
        self.fail_write = fail_write
        self.fail_rename = fail_rename
        self.deleted = []

    def write(self, path, content):
        if self.fail_write:
            self[path] = content[: len(content) // 2]
            raise RuntimeError("HDFS write failed: connection reset")
        self[path] = content

    def rename(self, source, destination):
        if self.fail_rename:
            raise RuntimeError("HDFS rename failed: 500")
        if destination in self:
            return False
        self[destination] = self.pop(source)
        return True

    def delete(self, path):
        self.deleted.append(path)
        return self.pop(path, None) is not None


def run(collected, *, producer=None, sources=("naver_news", "rss_a"), hdfs=None):
    """collect를 source -> (기사 목록 | 예외)로 바꿔 끼우고 한 번 실행한다. (결과, 저장 기록, producer)

    hdfs는 FakeHdfs로, 실행 사이에 같은 것을 넘기면 재시도처럼 원본이 남아 있다.
    저장 기록은 rename으로 최종 경로에 생긴 (경로, 내용)이다.
    """
    writes = []
    hdfs = FakeHdfs() if hdfs is None else hdfs
    hdfs = {} if hdfs is None else hdfs
    producer = producer or NewsProducer("kafka:29092", TOPIC, producer=FakeProducer())

    def fake_collect(source):
        value = collected[source]
        if isinstance(value, Exception):
            raise value
        return value, _stats(source)

    def fake_rename(source, destination):
        renamed = hdfs.rename(source, destination)
        if renamed:
            writes.append((destination, hdfs[destination]))
        return renamed

    with (
        patch.object(news_batch, "load_settings", return_value=SETTINGS),
        patch.object(news_batch, "collect", side_effect=fake_collect),
    ):
        result = news_batch.run_news_batch(
            RUN_AT,
            sources=sources,
            producer=producer,
            write=hdfs.write,
            read=hdfs.get,
            rename=fake_rename,
            delete=hdfs.delete,
        )
    return result, writes, producer


def test_raw_news_path_uses_korean_date_and_time(monkeypatch):
    monkeypatch.delenv("RAW_NEWS_ROOT", raising=False)
    late_night = datetime(2026, 12, 20, 15, 5, 9, tzinfo=timezone.utc)  # 한국 12/21 00:05:09

    assert news_batch.raw_news_path(late_night) == "/raw/news/dt=2026-12-21/news_000509.jsonl"
    assert news_batch.raw_news_path(RUN_AT, root="/test/raw/news/") == (
        "/test/raw/news/dt=2026-12-21/news_103000.jsonl"
    )
    monkeypatch.setenv("RAW_NEWS_ROOT", "/tmp/news")
    assert news_batch.raw_news_path(RUN_AT).startswith("/tmp/news/dt=2026-12-21/")


def test_same_messages_go_to_hdfs_and_kafka():
    result, writes, producer = run({"naver_news": [_article("1"), _article("2")], "rss_a": [_article("3")]})

    [(path, content)] = writes
    assert path == "/raw/news/dt=2026-12-21/news_103000.jsonl"
    lines = content.splitlines()
    assert len(lines) == 3 and content.endswith("\n")
    parsed = [message.parse_message(line.encode()) for line in lines]  # news.raw 계약 그대로
    assert [item["url"] for item in parsed] == [f"https://example.com/news/{i}" for i in "123"]

    sent = producer._producer.produced
    assert [value for _, _, value in sent] == [line.encode() for line in lines]
    assert all(topic == TOPIC for topic, _, _ in sent)
    assert (result.hdfs_path, result.messages, result.sent, result.delivered, result.failed) == (
        path,
        3,
        3,
        3,
        0,
    )
    assert [(s.source, s.collected) for s in result.sources] == [("naver_news", 2), ("rss_a", 1)]


def test_one_source_failing_does_not_stop_the_others():
    result, writes, _ = run({"naver_news": RuntimeError("naver down"), "rss_a": [_article("3")]})

    assert len(writes) == 1 and result.delivered == 1
    assert result.sources[0].errors == ["collect failed: naver down"]


def test_every_source_failing_fails_the_run():
    with pytest.raises(RuntimeError, match="every source failed"):
        run({"naver_news": RuntimeError("a"), "rss_a": RuntimeError("b")})


def test_nothing_collected_writes_and_sends_nothing():
    result, writes, producer = run({"naver_news": [], "rss_a": []})

    assert writes == [] and producer._producer.produced == []
    assert result.hdfs_path is None and result.messages == 0


def test_article_breaking_contract_is_left_out_of_both():
    broken = _article("x", title="   ")
    result, writes, _ = run({"naver_news": [_article("1"), broken], "rss_a": []})

    assert len(writes[0][1].splitlines()) == 1
    assert result.sources[0].invalid == 1 and result.sent == 1


def test_kafka_unreachable_fails_before_collecting():
    producer = NewsProducer("kafka:29092", "missing.topic", producer=FakeProducer())
    with (
        patch.object(news_batch, "collect") as collect,
        patch.object(news_batch, "load_settings", return_value=SETTINGS),
        pytest.raises(KafkaUnavailableError),
    ):
        news_batch.run_news_batch(RUN_AT, sources=("naver_news",), producer=producer, write=print)
    collect.assert_not_called()  # 네이버 호출도 하지 않는다


def test_delivery_failure_fails_the_run_but_keeps_the_raw_file():
    article = _article("1")
    key = message.make_article_id(article.url).encode()
    producer = NewsProducer("kafka:29092", TOPIC, producer=FakeProducer(fail_keys=[key]))

    with pytest.raises(RuntimeError, match="raw kept at /raw/news/dt=2026-12-21/news_103000.jsonl"):
        run({"naver_news": [article], "rss_a": []}, producer=producer)


def test_retry_resends_the_stored_raw_file_without_collecting_again():
    first, second = _article("1"), _article("2")
    failing = NewsProducer(
        "kafka:29092",
        TOPIC,
        producer=FakeProducer(fail_keys=[message.make_article_id(second.url).encode()]),
    )
    hdfs = FakeHdfs()
    with pytest.raises(RuntimeError, match="1 message"):
        run({"naver_news": [first, second], "rss_a": []}, producer=failing, hdfs=hdfs)
    [(path, stored)] = hdfs.items()

    # 재시도 때는 수집 결과가 달라져도 (기사 3) 처음 원본을 그대로 다시 보낸다
    result, writes, producer = run({"naver_news": [_article("3")], "rss_a": []}, hdfs=hdfs)

    assert writes == [] and hdfs == {path: stored}
    sent = producer._producer.produced
    assert [value for _, _, value in sent] == [line.encode() for line in stored.splitlines()]
    assert [key for _, key, _ in sent] == [message.make_article_id(a.url).encode() for a in (first, second)]
    assert (result.reused_raw, result.hdfs_path, result.sources) == (True, path, [])
    assert (result.messages, result.sent, result.delivered, result.failed) == (2, 2, 2, 0)


def test_first_run_collects_and_marks_raw_as_new():
    result, writes, _ = run({"naver_news": [_article("1")], "rss_a": []})

    assert len(writes) == 1 and result.reused_raw is False


def test_broken_raw_file_stops_without_collecting_or_overwriting():
    path = news_batch.raw_news_path(RUN_AT)
    hdfs = FakeHdfs({path: '{"not": "a news message"}\n'})

    with (
        patch.object(news_batch, "collect_messages") as collect_messages,
        pytest.raises(RuntimeError, match="invalid message at line 1"),
    ):
        run({"naver_news": [_article("1")], "rss_a": []}, hdfs=hdfs)
    collect_messages.assert_not_called()
    assert hdfs == {path: '{"not": "a news message"}\n'}


def test_raw_file_is_written_to_temp_path_then_renamed():
    hdfs = FakeHdfs()
    written = []
    original = hdfs.write

    def spy(path, content):
        written.append(path)
        original(path, content)

    hdfs.write = spy
    result, _, _ = run({"naver_news": [_article("1")], "rss_a": []}, hdfs=hdfs)

    [temp] = written
    assert temp.startswith("/raw/news/dt=2026-12-21/.news_103000.jsonl.tmp-")
    assert list(hdfs) == [result.hdfs_path]  # 임시 파일은 남지 않는다


@pytest.mark.parametrize("failure", ["fail_write", "fail_rename"])
def test_failed_upload_leaves_no_raw_file_and_retry_collects_again(failure):
    path = news_batch.raw_news_path(RUN_AT)
    hdfs = FakeHdfs(**{failure: True})

    with pytest.raises(RuntimeError, match="HDFS"):
        run({"naver_news": [_article("1"), _article("2")], "rss_a": []}, hdfs=hdfs)

    # 잘린 내용이 최종 경로에 남지 않고, 임시 파일도 지웠다
    assert path not in hdfs and dict(hdfs) == {}
    assert len(hdfs.deleted) == 1

    # 재시도는 원본이 없으니 새로 수집해 완전한 원본을 만든다
    hdfs.fail_write = hdfs.fail_rename = False
    result, writes, _ = run({"naver_news": [_article("1"), _article("2")], "rss_a": []}, hdfs=hdfs)
    assert result.reused_raw is False
    assert [p for p, _ in writes] == [path] and len(hdfs[path].splitlines()) == 2


def test_existing_raw_file_is_not_overwritten_by_rename():
    path = news_batch.raw_news_path(RUN_AT)
    hdfs = FakeHdfs()
    calls = []

    def read(p):  # 읽을 때는 없었는데, 저장하기 전에 겹쳐 돈 실행이 먼저 만들었다
        calls.append(p)
        return None

    def write(p, content):
        hdfs.write(p, content)
        hdfs[path] = "earlier run\n"

    with (
        patch.object(news_batch, "load_settings", return_value=SETTINGS),
        patch.object(news_batch, "collect", return_value=([_article("1")], _stats("naver_news"))),
        pytest.raises(RuntimeError, match="already exists, not overwritten"),
    ):
        news_batch.run_news_batch(
            RUN_AT,
            sources=("naver_news",),
            producer=NewsProducer("kafka:29092", TOPIC, producer=FakeProducer()),
            write=write,
            read=read,
            rename=hdfs.rename,
            delete=hdfs.delete,
        )
    assert dict(hdfs) == {path: "earlier run\n"}


def test_temp_file_delete_failure_keeps_original_error():
    hdfs = FakeHdfs(fail_rename=True)

    def broken_delete(path):
        raise RuntimeError("namenode gone")

    hdfs.delete = broken_delete
    with pytest.raises(RuntimeError, match="HDFS rename failed"):
        run({"naver_news": [_article("1")], "rss_a": []}, hdfs=hdfs)


# ── storage.hdfs.read_file ──────────────────────────


def _response(status, content=b""):
    return SimpleNamespace(status_code=status, content=content)


def test_hdfs_read_file_returns_text_or_none_when_missing():
    from storage import hdfs

    with patch.object(hdfs.requests, "get", return_value=_response(200, "기사\n".encode())) as get:
        assert hdfs.read_file("/raw/news/a.jsonl") == "기사\n"
    assert get.call_args.kwargs["params"]["op"] == "OPEN"

    with patch.object(hdfs.requests, "get", return_value=_response(404)):
        assert hdfs.read_file("/raw/news/missing.jsonl") is None

    with (
        patch.object(hdfs.requests, "get", return_value=_response(500)),
        pytest.raises(RuntimeError, match="HDFS read failed: 500"),
    ):
        hdfs.read_file("/raw/news/a.jsonl")


def _json_response(status, body):
    return SimpleNamespace(status_code=status, json=lambda: body)


def test_hdfs_rename_file_reports_existing_destination():
    from storage import hdfs

    with patch.object(hdfs.requests, "put", return_value=_json_response(200, {"boolean": True})) as put:
        assert hdfs.rename_file("/raw/news/.a.tmp-1", "/raw/news/a.jsonl") is True
    params = put.call_args.kwargs["params"]
    assert (params["op"], params["destination"]) == ("RENAME", "/raw/news/a.jsonl")

    with patch.object(hdfs.requests, "put", return_value=_json_response(200, {"boolean": False})):
        assert hdfs.rename_file("/raw/news/.a.tmp-1", "/raw/news/a.jsonl") is False

    with (
        patch.object(hdfs.requests, "put", return_value=_json_response(403, {})),
        pytest.raises(RuntimeError, match="HDFS rename failed: 403"),
    ):
        hdfs.rename_file("/raw/news/.a.tmp-1", "/raw/news/a.jsonl")


def test_hdfs_delete_file():
    from storage import hdfs

    with patch.object(hdfs.requests, "delete", return_value=_json_response(200, {"boolean": True})) as delete:
        assert hdfs.delete_file("/raw/news/.a.tmp-1") is True
    assert delete.call_args.kwargs["params"]["op"] == "DELETE"

    with (
        patch.object(hdfs.requests, "delete", return_value=_json_response(500, {})),
        pytest.raises(RuntimeError, match="HDFS delete failed: 500"),
    ):
        hdfs.delete_file("/raw/news/.a.tmp-1")


def test_result_is_json_serializable_for_xcom():
    from dataclasses import asdict

    result, _, _ = run({"naver_news": [_article("1")], "rss_a": []})

    assert json.loads(json.dumps(asdict(result)))["sources"][0]["source"] == "naver_news"


# ── DAG ─────────────────────────────────────────────


# data/airflow 폴더가 이름공간 패키지로 잡혀서 airflow.models까지 확인한다
@pytest.mark.skipif(
    importlib.util.find_spec("airflow.models") is None if importlib.util.find_spec("airflow") else True,
    reason="requires Apache Airflow",
)
def test_news_collect_dag_schedule_and_task(monkeypatch):
    from airflow.models import DagBag

    monkeypatch.delenv("NEWS_COLLECT_SCHEDULE", raising=False)
    path = Path(__file__).resolve().parents[1] / "airflow" / "dags" / "news_collect_dag.py"
    bag = DagBag(dag_folder=str(path), include_examples=False)
    assert bag.import_errors == {}
    dag = bag.dags["news_collect"]
    task = dag.get_task("collect_news")
    assert dag.schedule_interval == "*/10 * * * *"
    assert dag.timezone.name == "Asia/Seoul"
    assert not dag.catchup and dag.max_active_runs == 1
    assert task.retries == 2 and task.execution_timeout == timedelta(minutes=8)

