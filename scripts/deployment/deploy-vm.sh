#!/usr/bin/env bash
# Runs on the existing VM, using its current Compose project and private config.
set -Eeuo pipefail
umask 077
archive=$(realpath "$1")
checksum=$(realpath "$2")
sha="$3"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo 'Invalid release SHA'; exit 1; }
root="$HOME/Smart-City-Microservices"
state="$HOME/scms-deploy/cicd-state"
mkdir -p "$state"
exec 9>"$state/deploy.lock"
flock -w 60 9 || { echo 'Another deployment is active'; exit 1; }
for file in .env docker-compose.yml docker-compose.real-data.yml docker-compose.cloud.yml Caddyfile; do
  [[ -f "$root/$file" ]] || { echo "Required VM file missing: $file"; exit 1; }
done
for file in parking.json gasoline.json transit.sqlite; do
  [[ -s "$root/data/city/$file" ]] || { echo "Required dataset missing: $file"; exit 1; }
done
[[ "$(sha256sum "$archive" | cut -d' ' -f1)" == "$(cat "$checksum")" ]] || { echo 'Archive checksum mismatch'; exit 1; }
command -v rsync >/dev/null
command -v jq >/dev/null
sudo -n docker info >/dev/null
stage=$(mktemp -d "$state/stage.XXXXXXXX")
backup=$(mktemp -d "$state/backup.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
tar --no-same-owner --no-same-permissions -xzf "$archive" -C "$stage"
# Protect persistent and server-only files in both directions. Excluded paths
# are never deleted by rsync --delete (do not add --delete-excluded).
filters=(--include='/.env.example' --exclude='/.env' --exclude='/.env.*' --exclude='/docker-compose.cloud.yml' --exclude='/Caddyfile' --exclude='/data/' --exclude='/.git/' --exclude='node_modules/' --exclude='.venv*/' --exclude='__pycache__/' --exclude='.next/' --exclude='gha-creds-*.json')
# Ensure cloud-only auth modifications cannot silently disappear on deploy.
if grep -q 'AUTHENTIK_EMBEDDED_HTTPS' "$root/docker-compose.cloud.yml"; then
  grep -q 'AUTHENTIK_EMBEDDED_HTTPS' "$stage/frontend/src/lib/auth-flow.mjs" || { echo 'Cloud authentication source not present in release; refusing deployment.'; exit 1; }
fi
# Database/infra configuration changes need an explicit migration review.
for file in docker-compose.yml docker-compose.real-data.yml haproxy/haproxy.cfg; do
  cmp -s "$root/$file" "$stage/$file" || { echo "Manual infrastructure review required: $file changed. Deploy this change manually first."; exit 1; }
done
cd "$root"
dc() { sudo -n docker compose -p smart-city-microservices -f docker-compose.yml -f docker-compose.real-data.yml -f docker-compose.cloud.yml "$@"; }
# Test current configuration and make a source-only rollback snapshot.
dc config --quiet
rsync -a "${filters[@]}" "$root/" "$backup/"
# Make sure the prior working image IDs can be restored without a network build.
apps=(registry-1 registry-2 live-traffic traffic-predictor construction-incidents parking-analytics weather-analytics transit-analytics gasoline-analytics api-docs frontend)
rollback_tags=()
for service in "${apps[@]}"; do
  cid=$(dc ps -q "$service")
  [[ -n "$cid" ]] || { echo "Current service is not running: $service"; exit 1; }
  image=$(sudo -n docker inspect -f '{{.Image}}' "$cid")
  tag=$(sudo -n docker inspect -f '{{.Config.Image}}' "$cid")
  saved="scms-rollback/$service:$(basename "$backup" | tr '[:upper:]' '[:lower:]')"
  sudo -n docker image tag "$image" "$saved"
  rollback_tags+=("$saved|$tag")
done
printf '%s\n' "${rollback_tags[@]}" > "$backup/images.tsv"
verify() {
  local port
  for port in 8081 8082 8083 8084 8085 8086 8087 8090; do
    curl -fsS --max-time 8 "http://127.0.0.1:$port/ready" >/dev/null || return 1
  done
  local ids='["live-traffic","traffic-predictor","construction-incidents","parking-analytics","weather-analytics","transit-analytics","gasoline-analytics"]'
  curl -fsS --max-time 8 http://127.0.0.1:8090/v1/services | jq -e --argjson ids "$ids" '([.services[] | select(.healthy_instance_count > 0) | .service_id]) as $actual | ($ids - $actual | length) == 0' >/dev/null || return 1
  local app issuer authhost
  app=$(dc config --format json | jq -er '.services.frontend.environment.FRONTEND_PUBLIC_URL') || return 1
  issuer=$(dc config --format json | jq -er '.services["live-traffic"].environment.JWT_ISSUER') || return 1
  [[ "$app" == https://* && "$issuer" == https://* ]] || return 1
  authhost=${issuer#https://}; authhost=${authhost%%/*}
  local apphost=${app#https://}; apphost=${apphost%%/*}
  curl -fsS --max-time 15 --resolve "$apphost:443:127.0.0.1" "$app/" >/dev/null || return 1
  curl -fsS --max-time 15 --resolve "$authhost:443:127.0.0.1" "${issuer%/}/.well-known/openid-configuration" | jq -e --arg iss "$issuer" '.issuer == $iss' >/dev/null || return 1
}
wait_verify() {
  for _ in {1..18}; do
    if verify; then return 0; fi
    sleep 5
  done
  return 1
}
rollback() {
  echo 'Release failed; restoring prior source and application image tags.' >&2
  rsync -a --checksum --delete --exclude='/images.tsv' "${filters[@]}" "$backup/" "$root/" || return 1
  for pair in "${rollback_tags[@]}"; do
    sudo -n docker image tag "${pair%%|*}" "${pair#*|}" || return 1
  done
  dc up -d --no-build --wait --wait-timeout 240 || return 1
  wait_verify || return 1
  echo 'Previous application release restored. Database contents were not rolled back.'
}
echo "Deploying tested commit $sha"
if rsync -a --checksum --delete "${filters[@]}" "$stage/" "$root/" && dc config --quiet && dc build "${apps[@]}" && dc up -d --no-build --wait --wait-timeout 240 && wait_verify; then
  printf '%s\n' "$sha" > "$state/current-sha"
  echo "Deployment verified: $sha"
  # Keep most recent rollback snapshot. Older tagged images are removed only
  # from our own rollback namespace; never prune volumes or other images.
  for old in "$state"/backup.*; do
    [[ "$old" == "$backup" || ! -d "$old" ]] && continue
    if [[ -f "$old/images.tsv" ]]; then
      while IFS='|' read -r saved _; do
        [[ "$saved" == scms-rollback/* ]] && sudo -n docker image rm "$saved" >/dev/null 2>&1 || true
      done < "$old/images.tsv"
    fi
    rm -rf -- "$old"
  done
  # Uploaded source is not needed after successful deployment.
  rm -f -- "$archive" "$checksum"
else
  if ! rollback; then echo 'Automatic rollback failed; investigate on VM. Snapshot retained.' >&2; fi
  exit 1
fi
