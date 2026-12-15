#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Start a branch's preview on R2D2 (decision 0025): the image GitHub built for
# the branch's latest commit, with a fresh copy of the test sample and an empty
# data folder. It opens at R2D2's address on the home network, port 8484.
# Docker's published ports bypass R2D2's input firewall, so the address it is
# published on is what limits who reaches it: one address, never 0.0.0.0.
# CURATOR_PREVIEW_ADDRESS=127.0.0.1 keeps it on this machine only.
#
#   tools/preview.sh [branch]   start it (default: the current branch)
#   tools/preview.sh --stop     stop it and remove its container
#
# CURATOR_PREVIEW_PORT=8485 runs a second preview beside the first, with its
# own container and folders, for a branch that waits on another.
#
# Uses gh, docker and the downloaded test sample (tools/sample/download.py).
# The curator's AcoustID application key (decision 0015) comes from the
# repository's .env, which Git ignores, until image builds carry it.
set -euo pipefail

scratch=${CURATOR_SCRATCH:-$HOME/projects/scratch}
sample=${CURATOR_SAMPLE:-$scratch/curator-audio}
port=${CURATOR_PREVIEW_PORT:-8484}
# The address of the network the default route leads to (no packet is sent).
address=${CURATOR_PREVIEW_ADDRESS:-$(ip -4 route get 192.0.2.1 | sed -n 's/.* src \([0-9.]*\).*/\1/p')}
here=$scratch/curator-preview
name=gexis-curator-preview
if [ "$port" != "8484" ]; then
    here=$here-$port
    name=$name-$port
fi

if [ "${1:-}" = "--stop" ]; then
    docker rm -f "$name" >/dev/null 2>&1 && echo "Preview stopped." || echo "No preview was running."
    exit 0
fi

if [ -z "$address" ]; then
    echo "No network address found; set CURATOR_PREVIEW_ADDRESS." >&2
    exit 1
fi

branch=${1:-$(git rev-parse --abbrev-ref HEAD)}
head=$(git rev-parse "origin/$branch")
run=$(gh run list --workflow image.yml --branch "$branch" --commit "$head" --status success \
    --limit 1 --json databaseId --jq '.[0].databaseId // empty')
if [ -z "$run" ]; then
    echo "No finished image build for $branch at ${head:0:7} yet." >&2
    exit 1
fi

rm -rf "$here/image"
mkdir -p "$here/image"
gh run download "$run" --name curator-image --dir "$here/image"
image=$(gunzip -c "$here/image/curator-image.tar.gz" | docker load | sed -n 's/^Loaded image: //p')
rm -rf "$here/image"

docker rm -f "$name" >/dev/null 2>&1 || true
# Never a real library (decision 0011): a fresh copy of the free test sample.
rm -rf "$here/music" "$here/config"
mkdir -p "$here/config/plugins"
cp -a "$sample" "$here/music"
# The example plugins (tests/plugins): one to switch on and set, one refused.
for plugin in "$(git rev-parse --show-toplevel)"/tests/plugins/*/; do
    cp -a "$plugin" "$here/config/plugins/"
done

app_key=$(sed -n 's/^ACOUSTID_APP_KEY=//p' "$(git rev-parse --show-toplevel)/.env" 2>/dev/null || true)
# Passed by name, so the key never appears in a command line.
CURATOR_ACOUSTID_APP_KEY=$app_key docker run -d --name "$name" -p "$address:$port:8484" \
    -e PUID="$(id -u)" -e PGID="$(id -g)" -e CURATOR_ACOUSTID_APP_KEY \
    -v "$here/config:/config" -v "$here/music:/music" "$image" >/dev/null
for _ in $(seq 1 30); do
    if curl -fsS "http://$address:$port/api/health" >/dev/null 2>&1; then
        echo "Preview of $branch (${head:0:7}) at http://$address:$port"
        exit 0
    fi
    sleep 1
done
docker logs "$name" 2>&1 | tail -20
exit 1
