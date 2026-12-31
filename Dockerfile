FROM python:3.12-slim AS gateway

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY app ./app

RUN useradd --create-home --uid 1000 blog
USER blog

CMD ["python", "-m", "app.main"]

# Adds the tests. Used only by the "tests" service in docker-compose.yml.
FROM gateway AS tests
USER root
RUN pip install --no-cache-dir ".[dev]"
COPY tests ./tests
USER blog
CMD ["sh", "-c", "ruff check --no-cache . && ruff format --check --no-cache . && pytest"]
