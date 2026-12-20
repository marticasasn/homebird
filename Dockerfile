FROM python:3.12-slim
# Optional: build with --build-arg INSTALL_CLAUDE=1 to include the official Claude CLI.
ARG INSTALL_CLAUDE=0
RUN if [ "$INSTALL_CLAUDE" = "1" ]; then \
      apt-get update && apt-get install -y --no-install-recommends nodejs npm \
      && npm install -g @anthropic-ai/claude-code \
      && rm -rf /var/lib/apt/lists/*; \
    fi
RUN useradd --create-home --uid 10001 homebird
WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE ./
COPY src ./src
RUN pip install --no-cache-dir .
COPY doctor.py ./
USER homebird
WORKDIR /data
ENV HOMEBIRD_DB=/data/homebird.db HOMEBIRD_WORKDIR=/data/workdir HOMEBIRD_CONFIG=/data/config.toml
CMD ["python", "-m", "homebird"]
