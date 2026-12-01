FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONPATH=/app

WORKDIR /app

RUN groupadd --gid 10001 chronos \
    && useradd --uid 10001 --gid 10001 \
       --no-create-home chronos

COPY applications /app/applications
COPY backend /app/backend
COPY scripts/benchmark.py /app/scripts/benchmark.py

USER 10001:10001

ENTRYPOINT ["python", "/app/scripts/benchmark.py"]
