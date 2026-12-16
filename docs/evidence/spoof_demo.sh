#!/bin/bash
# Reproducible before/after X-Forwarded-For spoofing demo (real HTTP, real server).
# $1 = backend dir, $2 = port, $3 = label
set -u
DIR=$1; PORT=$2; LABEL=$3
DB=/tmp/ev/$LABEL.db; rm -f $DB
cd $DIR
APP_ENV=development DATABASE_URL=sqlite:///$DB SECRET_KEY=demo-secret-demo-secret-demo-secret JWT_SECRET_KEY=demo-jwt-demo-jwt-demo-jwt-demo-jwt \
  RATELIMIT_ENABLED=false /home/user/venv/bin/gunicorn -k eventlet -w 1 run:app --bind 127.0.0.1:$PORT --log-level warning > /tmp/ev/$LABEL.server.log 2>&1 &
PID=$!
sleep 4
B=http://127.0.0.1:$PORT
echo "=== $LABEL ($DIR) ==="
SIGNUP=$(curl -s -X POST $B/api/auth/signup -H 'Content-Type: application/json' -d '{"storeName":"Demo","email":"demo@store.com","platform":"Other","password":"supersecret"}')
SITE=$(echo $SIGNUP | python3 -c 'import sys,json;print(json.load(sys.stdin)["user"]["siteId"])')
TOK=$(echo $SIGNUP | python3 -c 'import sys,json;print(json.load(sys.stdin)["accessToken"])')
echo "site_id=$SITE"
echo "Attack: forged honeypot hit. Client-supplied X-Forwarded-For claims VICTIM 203.0.113.10;"
echo "the proxy (here: loopback, standing in for Render's proxy) appends the attacker's real IP 198.51.100.66."
echo "\$ curl -X POST $B/api/honeypot -H 'X-Forwarded-For: 203.0.113.10, 198.51.100.66' -d '{\"site_id\":\"$SITE\",\"session_key\":\"atk\",\"field_name\":\"trap_link\"}'"
curl -s -X POST $B/api/honeypot -H 'X-Forwarded-For: 203.0.113.10, 198.51.100.66' -d "{\"site_id\":\"$SITE\",\"session_key\":\"atk\",\"field_name\":\"trap_link\"}"; echo
echo "Blocklist afterwards:"
curl -s $B/api/dashboard/blocklist -H "Authorization: Bearer $TOK"; echo
kill $PID; wait $PID 2>/dev/null
