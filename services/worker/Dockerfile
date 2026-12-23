FROM python:3.11.18-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=/app
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --only-group worker --no-emit-project -o requirements.txt \
    && uv pip install --system --require-hashes -r requirements.txt
COPY packages/common ./common
COPY services/worker/ ./
CMD ["celery", "-A", "autotate_worker.app", "worker", "--loglevel=INFO"]
