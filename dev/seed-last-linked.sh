#!/usr/bin/env bash
# LOCAL TESTING ONLY. Creates demo orders in the local MES for the phone number that was
# most recently linked in the bot (press /start and share your contact first).
#   MES_API_CONTAINER=<name> ./dev/seed-last-linked.sh     (default: mebelix-mes-system-api-1)
set -euo pipefail
cd "$(dirname "$0")/.."
MES="${MES_API_CONTAINER:-mebelix-mes-system-api-1}"
PHONE=$(docker compose exec -T client-bot python -c "import os, sqlite3; r = sqlite3.connect(os.environ['DB_PATH']).execute('SELECT phone FROM tg_user ORDER BY linked_at DESC LIMIT 1').fetchone(); print(r[0] if r else '')" | tr -d '\r')
if [ -z "$PHONE" ]; then echo "Nobody has linked a phone yet: press /start in the bot and share your contact."; exit 1; fi
docker cp dev/seed_demo_orders.py "$MES:/tmp/seed_demo_orders.py"
docker exec -e PYTHONPATH=/app/backend "$MES" python /tmp/seed_demo_orders.py "$PHONE"
