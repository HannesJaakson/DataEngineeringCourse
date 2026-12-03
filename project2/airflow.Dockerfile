FROM apache/airflow:2.8.1-python3.11

# dbt debug checks Git by running git --help inside the container.
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
USER airflow
RUN git --help > /dev/null

# Install dbt, the Postgres provider and the XML parser at image build time.
COPY requirements-dbt.txt /tmp/requirements-dbt.txt

# Keep the Airflow version from the base image when pip resolves dependencies.
RUN pip install --no-cache-dir \
    "apache-airflow==2.8.1" \
    "apache-airflow-providers-postgres==5.10.0" \
    "lxml==5.1.0" \
    -r /tmp/requirements-dbt.txt
