# Образ сервиса регистрации событий вызовов (CTI-API).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CC_PORT=8080 \
    CC_JOURNAL=/data/journal.jsonl \
    CC_DRAIN=/data/drain

# Сервис работает от непривилегированного пользователя.
RUN useradd --system --uid 10001 --no-create-home ccapi \
    && mkdir /data \
    && chown ccapi /data

WORKDIR /srv
COPY app/ ./app/
USER ccapi
EXPOSE 8080
VOLUME ["/data"]

HEALTHCHECK --interval=10s --timeout=3s --retries=3 \
    CMD python3 -c "import urllib.request as r; \
r.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"

CMD ["python3", "-m", "app.cc_api"]
