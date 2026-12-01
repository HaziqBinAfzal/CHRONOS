FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

RUN groupadd --gid 10001 chronos \
    && useradd --uid 10001 --gid 10001 \
       --no-create-home chronos

COPY applications /app/applications
COPY tests/unit /app/tests/unit

USER 10001:10001

EXPOSE 8080

CMD ["python", "-m", "applications.reference.server"]
