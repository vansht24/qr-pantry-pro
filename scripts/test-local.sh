#!/bin/bash
# No inherited cloud or PostgreSQL settings. Use a private socket and new cluster.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ "${1:-}" != --clean ]]; then
  exec env -i HOME="$HOME" USER="$USER" PATH="$PATH" CHROME_PATH="${CHROME_PATH:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}" bash "$0" --clean
fi
source .venv/bin/activate
export LC_ALL=en_US.UTF-8
export PATH="$(brew --prefix postgresql@16)/bin:$PATH"
umask 077
root="$(mktemp -d /private/tmp/pantry-qa.XXXXXXXX)"
export PGHOST="$root" PGPORT=55442
initdb -D "$root/data" -A trust --no-locale -E UTF8 >/dev/null
pg_ctl -D "$root/data" -o "-k $root -h '' -p 55442" -l "$root/postgres.log" start
trap 'pg_ctl -D "$root/data" stop -m fast' EXIT
createdb pantrypal_test
export APP_ENV=test DATABASE_URL="postgresql:///pantrypal_test?host=$root&port=55442" BROWSER_TEST=1
export JWT_ACCESS_SECRET="$(openssl rand -hex 32)" JWT_REFRESH_SECRET="$(openssl rand -hex 32)"
python -m backend.bootstrap
alembic upgrade head
ruff check backend
mypy backend
npm run check
npm run build
python -m pytest -q --tb=no
# Use fresh local server processes for each group so unrelated fixtures don't
# share one IP's authentication quota. Keep application rate limits unchanged.
node_modules/.bin/playwright test tests/integration --output="$root/api"
node_modules/.bin/playwright test tests/e2e --grep-invert '@integrity' --output="$root/browser"
node_modules/.bin/playwright test tests/e2e --grep '@integrity' --output="$root/integrity"
