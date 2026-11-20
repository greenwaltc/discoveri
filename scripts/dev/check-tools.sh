#!/bin/sh
set -eu

cd "$(dirname "$0")/../.."

if ! command -v mise >/dev/null 2>&1; then
    printf '%s\n' 'Install mise first. See project_plan/local-development.md.' >&2
    exit 1
fi

mise lock --check
missing=$(mise ls --project --missing --no-header)
if [ -n "$missing" ]; then
    printf 'Missing pinned tools:\n%s\nRun mise install --locked from the repository root.\n' "$missing" >&2
    exit 1
fi

printf '%s\n' 'All pinned project CLI tools are installed.'
