#!/usr/bin/env bash
# Smoke-test a running stack: web serves, API health/version OK, API ready (DB reachable).
set -euo pipefail
API_URL="${API_URL:-http://localhost:8000}"
WEB_URL="${WEB_URL:-http://localhost:3000}"
fail=0

check() {
  local name="$1" url="$2" expect="$3"
  local code
  code=$(curl -s -o /tmp/kvl-smoke-body -w '%{http_code}' --max-time 10 "$url" || echo "000")
  if [[ "$code" == "$expect" ]]; then
    printf '  PASS  %-22s %s (%s)\n' "$name" "$url" "$code"
  else
    printf '  FAIL  %-22s %s (got %s, want %s)\n' "$name" "$url" "$code" "$expect"
    fail=1
  fi
}

echo "KVL AI CALL smoke test"
check "api health" "$API_URL/api/v1/health" 200
check "api version" "$API_URL/api/v1/version" 200
check "api ready (db)" "$API_URL/api/v1/ready" 200
grep -q '"status":"ready"' /tmp/kvl-smoke-body || { echo "  FAIL  readiness body not ready"; fail=1; }
check "web sign-in page" "$WEB_URL/login" 200
check "web 404" "$WEB_URL/login/__smoke_missing__" 404
# Protected pages redirect anonymous visitors to sign-in (server-side).
check "web protected redirect" "$WEB_URL/control-center" 307
# Same-origin API proxy (browser path) and auth enforcement.
check "web api proxy health" "$WEB_URL/api/v1/health" 200
check "api me (anonymous)" "$WEB_URL/api/v1/auth/me" 401

csp=$(curl -s -D - -o /dev/null "$WEB_URL/login" | tr -d '\r' | sed -n 's/^[Cc]ontent-[Ss]ecurity-[Pp]olicy: //p')
if [[ "$csp" == *"'nonce-"* && "$csp" == *"frame-ancestors 'none'"* ]]; then echo "  PASS  csp                    nonce-based policy"; else echo "  FAIL  csp (got '$csp')"; fail=1; fi

# CORS: browser origin must be allowed to call the API.
acao=$(curl -s -D - -o /dev/null -H "Origin: $WEB_URL" "$API_URL/api/v1/health" | tr -d '\r' | awk -F': ' 'tolower($1)=="access-control-allow-origin"{print $2}')
if [[ "$acao" == "$WEB_URL" ]]; then echo "  PASS  cors                   $WEB_URL allowed"; else echo "  FAIL  cors (got '$acao')"; fail=1; fi

exit $fail
