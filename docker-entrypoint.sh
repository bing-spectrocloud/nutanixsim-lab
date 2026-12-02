#!/bin/sh
# nutanixsim-lab container entrypoint: serve the Prism API on $PORT.
#
# There is no external simulator to start (unlike vcsim-lab): the API
# loads every environment under environments/ at startup — or only
# the ones named in NUTANIXSIM_ENVS — and serves them from memory.
# Render injects $PORT; locally it defaults to 9440.
set -e
export API_HOST="${API_HOST:-0.0.0.0}"
exec python scripts/serve_api.py --host "$API_HOST" --port "${PORT:-9440}"
