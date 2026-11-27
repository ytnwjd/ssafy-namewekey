FROM apache/airflow:2.10.5-python3.10

USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless procps fonts-nanum \
    && rm -rf /var/lib/apt/lists/*

ARG POSTGRES_JDBC_VERSION=42.7.15
RUN mkdir -p /opt/airflow/jdbc \
    && curl --fail --silent --show-error --location \
        "https://repo.maven.apache.org/maven2/org/postgresql/postgresql/${POSTGRES_JDBC_VERSION}/postgresql-${POSTGRES_JDBC_VERSION}.jar" \
        --output /opt/airflow/jdbc/postgresql.jar

RUN install -d -o airflow -g root /opt/airflow/reports
USER airflow
COPY requirements.txt /tmp/news-batch-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==2.10.5" \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-2.10.5/constraints-3.10.txt" \
    -r /tmp/news-batch-requirements.txt
