#!/bin/sh
# Pull the newest TPLI Studio code and rebuild. Run from the app folder on Unraid.
set -e
cd "$(dirname "$0")"
git pull --ff-only
docker compose up -d --build
docker compose ps
echo "Updated. Database changes apply by themselves at start."
