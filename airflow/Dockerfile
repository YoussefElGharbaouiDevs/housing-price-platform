FROM apache/airflow:2.8.0-python3.10

# Spark needs a JVM
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
    && rm -rf /var/lib/apt/lists/*

# Kafka source/sink, S3A (MinIO) and Delta Lake connectors, matching pyspark 3.5.3 / Hadoop 3.3.4
RUN mkdir -p /opt/spark-jars && cd /opt/spark-jars \
    && curl -fsSL --retry 5 --remote-name-all \
        https://repo1.maven.org/maven2/org/apache/spark/spark-sql-kafka-0-10_2.12/3.5.3/spark-sql-kafka-0-10_2.12-3.5.3.jar \
        https://repo1.maven.org/maven2/org/apache/spark/spark-token-provider-kafka-0-10_2.12/3.5.3/spark-token-provider-kafka-0-10_2.12-3.5.3.jar \
        https://repo1.maven.org/maven2/org/apache/kafka/kafka-clients/3.4.1/kafka-clients-3.4.1.jar \
        https://repo1.maven.org/maven2/org/apache/commons/commons-pool2/2.11.1/commons-pool2-2.11.1.jar \
        https://repo1.maven.org/maven2/org/apache/hadoop/hadoop-aws/3.3.4/hadoop-aws-3.3.4.jar \
        https://repo1.maven.org/maven2/com/amazonaws/aws-java-sdk-bundle/1.12.262/aws-java-sdk-bundle-1.12.262.jar \
        https://repo1.maven.org/maven2/io/delta/delta-spark_2.12/3.3.0/delta-spark_2.12-3.3.0.jar \
        https://repo1.maven.org/maven2/io/delta/delta-storage/3.3.0/delta-storage-3.3.0.jar

USER airflow
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && ln -s /opt/spark-jars/*.jar "$(python -c 'import pyspark, os; print(os.path.dirname(pyspark.__file__))')/jars/"

# Created here so the volume mounted on it belongs to the airflow user
RUN mkdir -p /opt/airflow/checkpoints
