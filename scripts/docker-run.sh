#!/bin/sh
# Run the generator in the image already built; never builds. All arguments go to the CLI.
set -eu
cd "$(dirname "$0")/.."

# Docker's own message stays visible: it may be a permission problem, not a missing image.
if ! docker image inspect video-generator >/dev/null; then
    echo "The video-generator image is not available: build it with scripts/docker-build.sh" >&2
    exit 1
fi

if [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}" ] && [ -f .env ]; then
    CLAUDE_CODE_OAUTH_TOKEN=$(sed -n 's/^CLAUDE_CODE_OAUTH_TOKEN=//p' .env | tail -n 1 | tr -d "\"' \r")
fi
export CLAUDE_CODE_OAUTH_TOKEN

mkdir -p output
if [ -n "${SUDO_UID:-}" ]; then
    chown "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" output
fi
# `-e NAME` without a value takes it from the environment: the token is not on the command line.
# Under sudo, the files still belong to the user who called it.
exec docker run --rm \
    -e CLAUDE_CODE_OAUTH_TOKEN \
    --user "${SUDO_UID:-$(id -u)}:${SUDO_GID:-$(id -g)}" \
    -v "$PWD/output:/app/output" \
    video-generator "$@"
