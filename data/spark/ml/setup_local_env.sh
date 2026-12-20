#!/usr/bin/env bash

# 프로젝트 루트와 가상환경을 확인한다.
# JDK 17과 PySpark 실행 환경을 설정한다.

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"

if [ ! -f "$PROJECT_ROOT/.venv/Scripts/activate" ]; then
    echo "FAIL: Python virtual environment not found"
    return 1
fi

source "$PROJECT_ROOT/.venv/Scripts/activate"

# 설치된 JDK 17을 탐색한다.

JDK17_PATH=""

for BASE in \
    "/c/Program Files/Eclipse Adoptium" \
    "$HOME/AppData/Local/Programs/Eclipse Adoptium"
do
    for DIR in "$BASE"/jdk-17*
    do
        if [ -f "$DIR/bin/java.exe" ] && \
           [ -f "$DIR/bin/javac.exe" ]; then

            JDK17_PATH="$DIR"
            break 2

        fi
    done
done

if [ -z "$JDK17_PATH" ]; then
    echo "FAIL: JDK 17 not found"
    return 1
fi

# 현재 Shell 세션에 Java 환경을 적용한다.

export JAVA_HOME="$(cygpath -w "$JDK17_PATH")"
export PATH="$JDK17_PATH/bin:$PATH"

hash -r

# 실제 Python 실행 파일을 Spark에 지정한다.

export PYSPARK_PYTHON="$(python -c 'import sys; print(sys.executable)')"

export PYSPARK_DRIVER_PYTHON="$PYSPARK_PYTHON"

export SPARK_LOCAL_IP=127.0.0.1

# 설정 결과를 출력한다.

echo "===== WEKEY LOCAL ML ENVIRONMENT ====="

echo "PROJECT_ROOT=$PROJECT_ROOT"
echo "JAVA_HOME=$JAVA_HOME"
echo "PYSPARK_PYTHON=$PYSPARK_PYTHON"
echo "SPARK_LOCAL_IP=$SPARK_LOCAL_IP"

python --version
java -version

echo "Local ML Environment: CONFIGURED"
