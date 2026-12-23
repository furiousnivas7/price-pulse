# Price Pulse image: the scheduler (`price-pulse run`) and the dashboard use the same image.
# Built by deploy/docker-compose.yml; see docs/deployment.md.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_PATH=/data/price_pulse.db

# Runs as an unprivileged user; /data is the only writable place (a volume).
RUN useradd --create-home --uid 10001 pricepulse \
    && mkdir /data \
    && chown pricepulse:pricepulse /data

WORKDIR /app

# 1) Dependencies only, so code changes don't reinstall them (faster rebuilds).
COPY pyproject.toml README.md LICENSE ./
RUN mkdir -p src/price_pulse && touch src/price_pulse/__init__.py \
    && pip install ".[dashboard]" \
    && pip uninstall -y price-pulse \
    && rm -rf src build

# 2) The application itself.
COPY src ./src
RUN pip install --no-deps . && rm -rf build

USER pricepulse
VOLUME ["/data"]

CMD ["price-pulse", "run"]
