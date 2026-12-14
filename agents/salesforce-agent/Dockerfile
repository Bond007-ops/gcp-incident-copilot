FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.15 /uv /bin/uv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 UV_LINK_MODE=copy \
    PATH=/code/.venv/bin:$PATH
WORKDIR /code
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project && uv cache clean
RUN useradd --create-home --uid 10001 appuser
COPY ./app ./app
ARG AGENT_VERSION=1.0.0
ENV AGENT_VERSION=$AGENT_VERSION
USER appuser
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn app.fast_api_app:app --host 0.0.0.0 --port \"${PORT:-8080}\""]
