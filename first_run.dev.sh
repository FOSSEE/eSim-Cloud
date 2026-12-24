#!/usr/bin/env bash
# Keep the legacy entry point on the same non-destructive bootstrap path.
exec bash "$(dirname "${BASH_SOURCE[0]}")/setup-dev.sh" "$@"
