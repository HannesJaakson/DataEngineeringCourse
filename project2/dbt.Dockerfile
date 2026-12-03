FROM python:3.11-slim

# The standalone CLI runs the same Git check during dbt debug.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-dbt.txt /tmp/requirements-dbt.txt
RUN pip install --no-cache-dir -r /tmp/requirements-dbt.txt

WORKDIR /dbt
# Keep the container running so students can exec into it
CMD ["tail", "-f", "/dev/null"]
