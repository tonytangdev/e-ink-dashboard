#!/usr/bin/env sh
# Prépare kindle/dist/ : kindle-dash (binaires ARM de la release officielle)
# + nos fichiers adaptés à la Paperwhite. Ensuite, copier le contenu de dist/
# à la racine de la Kindle (USB) : dist/dashboard -> /mnt/us/dashboard,
# dist/documents/Dashboard.sh -> /mnt/us/documents (lanceur, comme KOReader.sh),
# dist/extensions -> /mnt/us/extensions (seulement si KUAL est installé).
set -eu
cd "$(dirname "$0")"
VERSION=v1.0.0-beta.4
TGZ="cache/kindle-dash-$VERSION.tgz"

mkdir -p cache
[ -f "$TGZ" ] || curl -fL -o "$TGZ" \
  "https://github.com/pascalw/kindle-dash/releases/download/$VERSION/kindle-dash-$VERSION.tgz"

rm -rf dist
mkdir -p dist/dashboard dist/extensions/kindle-dash dist/documents
tar -xzf "$TGZ" -C dist/dashboard
cp dash.sh dist/dashboard/dash.sh
cp local/env.sh local/fetch-dashboard.sh dist/dashboard/local/
[ -f local/env.perso.sh ] && cp local/env.perso.sh dist/dashboard/local/env.sh
cp kual/config.xml kual/menu.json dist/extensions/kindle-dash/
cp Dashboard.sh dist/documents/
chmod +x dist/dashboard/*.sh dist/dashboard/local/*.sh

echo "Prêt : $(pwd)/dist"
grep DASH_URL= dist/dashboard/local/env.sh
