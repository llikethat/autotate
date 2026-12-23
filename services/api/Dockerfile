FROM python:3.11.18-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=/app
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --only-group api --no-emit-project -o requirements.txt \
    && uv pip install --system --require-hashes -r requirements.txt
COPY packages/common ./common
COPY prompts ./prompts
COPY services/api/ ./
CMD ["uvicorn", "autotate_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
