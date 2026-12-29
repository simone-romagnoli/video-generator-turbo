#!/bin/sh
# Build the image. It does not run anything.
set -eu
cd "$(dirname "$0")/.."
exec docker build -t video-generator .
