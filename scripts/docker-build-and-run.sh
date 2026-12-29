#!/bin/sh
# Build the image, then run the generator in it. All arguments go to the CLI.
set -eu
"$(dirname "$0")/docker-build.sh"
exec "$(dirname "$0")/docker-run.sh" "$@"
