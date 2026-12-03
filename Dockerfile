# SwampSales runtime image.
FROM python:3.12-slim@sha256:a0f57064cbdcd6285fa45f51237ab0b35ea8ebaed06a1f5973e89e19dfb86704

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN groupadd -g 10001 app \
 && useradd -u 10001 -g 10001 -M -s /usr/sbin/nologin app \
 && mkdir /data && chown 10001:10001 /data

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
RUN pip install . && rm -rf /app/src

USER 10001:10001
ENV DATABASE_PATH=/data/swampsales.db
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"]

CMD ["uvicorn", "--factory", "swampsales.main:create_app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
