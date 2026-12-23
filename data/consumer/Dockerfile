# PyFlink runtime shared by the session JobManager and TaskManager.
FROM flink:1.19.3-scala_2.12-java17

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-pip python-is-python3 curl \
    && rm -rf /var/lib/apt/lists/*

ARG FLINK_VERSION=1.19.3
ARG KAFKA_CONNECTOR_VERSION=3.2.0-1.19
RUN python3 -m pip install --no-cache-dir "apache-flink==${FLINK_VERSION}" \
    && python3 -m pip install --no-cache-dir \
       requests python-dotenv PyYAML "psycopg[binary]" confluent-kafka \
    && curl -fL "https://repo.maven.apache.org/maven2/org/apache/flink/flink-sql-connector-kafka/${KAFKA_CONNECTOR_VERSION}/flink-sql-connector-kafka-${KAFKA_CONNECTOR_VERSION}.jar" \
       -o /opt/flink/lib/flink-sql-connector-kafka-${KAFKA_CONNECTOR_VERSION}.jar

WORKDIR /opt/flink/usrlib
COPY common/ /opt/flink/usrlib/common/
COPY config/ /opt/flink/usrlib/config/
COPY consumer/ /opt/flink/usrlib/consumer/
COPY storage/ /opt/flink/usrlib/storage/
COPY collector/ /opt/flink/usrlib/collector/
ENV PYTHONPATH=/opt/flink/usrlib

USER flink
