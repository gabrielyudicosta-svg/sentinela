FROM python:3.12-slim AS base

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1

WORKDIR /app

# dependências primeiro, para aproveitar o cache de camadas
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
COPY configs ./configs
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH"

# usuário sem privilégios
RUN useradd --create-home sentinela && mkdir -p /app/data && chown -R sentinela /app/data
USER sentinela

ENTRYPOINT ["sentinela-sim"]
CMD ["--config", "configs/sim_small.yaml", "--out", "data/raw"]
