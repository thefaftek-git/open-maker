#!/bin/bash
# Builds the page for friends, under a name of its own: build.sh "The Workshop". It needs Node.js and web/node_modules, and lands in friends/page
set -eu; cd "$(dirname "$0")/../web"; export VITE_CALLED=${1:?the name}
exec npx --no-install vite build
