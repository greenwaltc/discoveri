#!/bin/sh
# Use the selected local Docker engine. Only startup workflows may start Colima.
set -eu

context=$(docker context show)
if [ -z "${DOCKER_CONTEXT:-}" ] && [ -n "${DOCKER_HOST:-}" ]; then
    endpoint=$DOCKER_HOST
else
    endpoint=$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}')
fi

case "$endpoint" in
    unix://*) ;;
    *)
        printf '%s\n' 'Select a local Docker context backed by a Unix socket.' >&2
        exit 1
        ;;
esac

printf 'Docker context: %s\n' "$context"
if docker info >/dev/null 2>&1; then
    exit 0
fi

if [ "$1" = start ] && [ "$context" = colima ] && [ -z "${DOCKER_HOST:-}" ] &&
    command -v colima >/dev/null 2>&1; then
    colima start --runtime docker
fi

if ! docker info >/dev/null; then
    printf '%s\n' 'Start the selected Docker engine and retry.' >&2
    exit 1
fi
