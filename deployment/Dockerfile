ARG PYTHON_BASE=public.ecr.aws/docker/library/python:3.12-slim
FROM ${PYTHON_BASE} AS dependencies
WORKDIR /build
COPY requirements.linux-amd64.lock ./
COPY wheelhouse/ ./wheelhouse/
RUN python -m venv /opt/researchtrace-venv \
    && /opt/researchtrace-venv/bin/pip install --no-cache-dir --require-hashes \
       --no-index --find-links=wheelhouse -r requirements.linux-amd64.lock \
    && /opt/researchtrace-venv/bin/pip check

FROM ${PYTHON_BASE}
WORKDIR /app
ENV PATH=/opt/researchtrace-venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_THREAD_LIMIT=1 \
    RESEARCHTRACE_DATA_DIR=/app/data/library \
    RESEARCHTRACE_TESSDATA_DIR=/app/data/tessdata
COPY --from=dependencies /opt/researchtrace-venv /opt/researchtrace-venv
COPY src/ ./src/
COPY judge_web.py /tmp/judge_web.py
RUN python /tmp/judge_web.py \
    && rm /tmp/judge_web.py \
    && chmod -R a+rX /app/src \
    && install -d -o 10001 -g 10001 /app/data/library /app/data/tessdata
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "src.app:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]
