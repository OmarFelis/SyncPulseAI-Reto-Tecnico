#!/usr/bin/env bash
set -euo pipefail

case "${PUBLIC_API_BASE_URL:-}" in
  https://*/api/v1) ;;
  *) echo "Configura PUBLIC_API_BASE_URL con la URL HTTPS de la API y /api/v1." >&2
     exit 1 ;;
esac

flutter_version=3.50.0
flutter_sdk_dir="$(mktemp -d)"
trap 'rm -rf "$flutter_sdk_dir"' EXIT

git clone --depth 1 --branch "$flutter_version" \
  https://github.com/flutter/flutter.git "$flutter_sdk_dir/flutter"
flutter_bin="$flutter_sdk_dir/flutter/bin/flutter"

cd "$(dirname "$0")"
"$flutter_bin" pub get
"$flutter_bin" build web --release \
  --dart-define="API_BASE_URL=$PUBLIC_API_BASE_URL" \
  --dart-define=DEMO_CODE_REQUIRED=true
