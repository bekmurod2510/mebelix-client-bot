# LOCAL TESTING ONLY. Creates demo orders in the local MES for the phone number that was
# most recently linked in the bot (press /start and share your contact first).
#   .\dev\seed-last-linked.ps1 [-MesContainer mebelix-mes-system-api-1]
param([string]$MesContainer = "mebelix-mes-system-api-1")
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$code = "import os, sqlite3; r = sqlite3.connect(os.environ['DB_PATH']).execute('SELECT phone FROM tg_user ORDER BY linked_at DESC LIMIT 1').fetchone(); print(r[0] if r else '')"
$phone = (docker compose exec -T client-bot python -c $code | Out-String).Trim()
if (-not $phone) { Write-Host "Nobody has linked a phone yet: press /start in the bot and share your contact."; exit 1 }
docker cp dev/seed_demo_orders.py "${MesContainer}:/tmp/seed_demo_orders.py"
docker exec -e PYTHONPATH=/app/backend $MesContainer python /tmp/seed_demo_orders.py $phone
