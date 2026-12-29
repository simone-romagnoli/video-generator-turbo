FROM node:22-trixie-slim AS node

FROM python:3.12-slim-trixie

ARG LEMO_OPUSCAR_COMMIT=439b98af08b04400f8fd8a8dd19cd773c0c96532
ARG CLAUDE_CODE_VERSION=2.1.357

ENV LEMO_OPUSCAR_HOME=/opt/lemo-opuscar \
    PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright \
    HF_HOME=/opt/huggingface

COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm

# Trixie has ffmpeg 7, which the library requires.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ca-certificates curl git ffmpeg fonts-dejavu-core fonts-liberation fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir uv==0.9.3 \
    && npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" \
    && claude --version

# The library at a pinned commit, without `git config lemo.managed`: it never updates itself.
RUN git init -q "$LEMO_OPUSCAR_HOME" \
    && cd "$LEMO_OPUSCAR_HOME" \
    && git fetch -q --depth 1 https://github.com/lemomo-ai/lemo-opuscar.git "$LEMO_OPUSCAR_COMMIT" \
    && git checkout -q FETCH_HEAD \
    && rm -rf .git styleboard

# Everything a film needs, so that nothing is installed at run time.
RUN cd "$LEMO_OPUSCAR_HOME" \
    && sh plugin/skills/lemo-opuscar/scripts/setup.sh deps voice music \
    && node node_modules/playwright-core/cli.js install-deps chromium-headless-shell \
    && sh tools/fetch.sh hdri \
    && sh tools/fetch.sh instruments all \
    && .venv/bin/python -c "from faster_whisper.utils import download_model; download_model('base.en')" \
    && rm -rf /var/lib/apt/lists/* /root/.cache /root/.npm \
    && chmod -R a+rX,go-w "$LEMO_OPUSCAR_HOME" "$PLAYWRIGHT_BROWSERS_PATH" "$HF_HOME"

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src src
COPY .claude/agents .claude/agents
RUN uv pip install --system --no-cache -e . && mkdir output && chown 1000:1000 output

ENV VIDEO_GENERATOR_CONTAINER=1 \
    HOME=/nonexistent \
    LEMO_ANGLE=swiftshader \
    LEMO_FETCH=0 \
    HF_HUB_OFFLINE=1 \
    DISABLE_AUTOUPDATER=1
# HOME does not exist for the CLI, so that no agent can plant configuration it would load
# (e.g. ~/.aws/config); Claude gets HOME=/tmp.
USER 1000:1000
# No init process: it would hold the AWS credential variables where the agents can read them.
ENTRYPOINT ["video-generator"]
