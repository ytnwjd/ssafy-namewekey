"""Flink 수명주기에 PostgreSQL 작성기를 연결한다."""

from pyflink.datastream.functions import MapFunction

from consumer.bluesky_pg_sink import PostgresWindowWriter


class PostgresWindowFunction(MapFunction):
    def __init__(self):
        self.writer = None

    def open(self, runtime_context):
        self.writer = PostgresWindowWriter()

    def map(self, value):
        if self.writer is None:
            raise RuntimeError("PG function is not open")
        return self.writer(value)

    def close(self):
        if self.writer is not None:
            try:
                self.writer.close()
            finally:
                self.writer = None
