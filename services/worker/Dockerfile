FROM python:3.11.18-slim-trixie
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH=/app
# FFmpeg and FFprobe read MOV and MP4 plates. The minor series is pinned, so security updates
# of the same series still install.
RUN sed -i "s|http://deb.debian.org|https://deb.debian.org|g" /etc/apt/sources.list.d/debian.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends "ffmpeg=7:7.1*" \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir uv==0.11.32
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --only-group worker --no-emit-project -o requirements.txt \
    && uv pip install --system --require-hashes -r requirements.txt
COPY packages/common ./common
COPY prompts ./prompts
COPY services/worker/ ./
COPY services/api/autotate_api ./autotate_api
CMD ["celery", "-A", "autotate_worker.app", "worker", "--loglevel=INFO"]
