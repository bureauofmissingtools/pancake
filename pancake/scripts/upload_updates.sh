#!/usr/bin/env bash
# Publish immutable files first and advance the signed pointers last.
set -euo pipefail
: "${CLOUDFLARE_API_TOKEN:?}" "${ACCOUNT_ID:?}"
access=$(printf 'Authorization: Bearer %s\n' "$CLOUDFLARE_API_TOKEN" |
  curl -fsS --header @- https://api.cloudflare.com/client/v4/user/tokens/verify |
  jq -er '.result | select(.status == "active").id')
secret=$(printf '%s' "$CLOUDFLARE_API_TOKEN" | sha256sum | cut -d' ' -f1)
printf '::add-mask::%s\n' "$access" "$secret"
unset CLOUDFLARE_API_TOKEN
cd "$1"
upload_update_file() {
  local path=$1 digest cache
  digest=$(sha256sum "$path" | cut -d' ' -f1)
  cache='no-cache, no-store'
  case "$path" in
    pool/*|*/by-hash/*) cache='public, max-age=31536000, immutable' ;;
  esac
  printf 'user = "%s:%s"\n' "$access" "$secret" |
    curl -fsS --config - --aws-sigv4 'aws:amz:auto:s3' \
      -H "x-amz-content-sha256: $digest" -H "Cache-Control: $cache" \
      --upload-file "$path" "https://$ACCOUNT_ID.r2.cloudflarestorage.com/pancake-native-updates/$path"
  printf 'Published %s\n' "$path"
}
for file in pool/* pancake.asc dists/*/main/binary-amd64/by-hash/*/* dists/*/main/binary-amd64/Packages* dists/*/Release dists/*/InRelease updates/*.json; do
  upload_update_file "$file"
done
