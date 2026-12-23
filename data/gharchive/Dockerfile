# GitHub 트렌드 스냅샷 갱신용 (scripts/refresh-gharchive.sh). 코드는 넣지 않고 실행할 때 마운트한다
FROM apache/spark:3.5.4-scala2.12-java17-python3-ubuntu

USER root
RUN python3 -m pip install --no-cache-dir "requests==2.32.3"
