#!/usr/bin/env bash
# 用真实 Nginx 容器和一个回显后端检查 infra/nginx（S28e-AC-10）：来源地址、限流、压缩、安全头、站点密码、HTTPS。
# 不需要构建镜像和数据库。用法：make check-nginx
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=$(sed -n 's/^FROM \(nginx:.*\)$/\1/p' infra/web.Dockerfile)
ID=ngxcheck-$$
TMP=$(mktemp -d)
cleanup() {
  docker rm -f "$ID-web" "$ID-back" >/dev/null 2>&1 || true
  docker network rm "$ID" >/dev/null 2>&1 || true
  rm -rf "$TMP"
}
trap cleanup EXIT
fail=0
ok() { if [ "$2" = "$3" ]; then echo "  通过 $1"; else echo "  失败 $1：应为「$3」，实际「$2」"; fail=1; fi; }

# 回显后端：把收到的请求头原样返回
cat > "$TMP/echo.py" <<'PY'
import http.server, json
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if "drop=1" in self.path:  # 不回答就断开，模拟后端出错
            self.close_connection = True
            return
        body = json.dumps({k.lower(): v for k, v in self.headers.items()} | {"pad": "x" * 2000}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if "stream" in self.path else "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    do_POST = do_GET
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("", 8000), H).serve_forever()
PY
mkdir -p "$TMP/html/m" "$TMP/certs"
head -c 5000 /dev/zero | tr '\0' 'a' > "$TMP/html/m/app.js"
echo '<html></html>' > "$TMP/html/m/index.html"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -keyout "$TMP/certs/privkey.pem" -out "$TMP/certs/fullchain.pem" 2>/dev/null
chmod -R a+rX "$TMP"

docker network create "$ID" >/dev/null
docker run -d --name "$ID-back" --network "$ID" --network-alias backend \
  -v "$TMP/echo.py:/echo.py:ro" python:3.14-slim python /echo.py >/dev/null

start() { # 配置文件 站点密码
  docker rm -f "$ID-web" >/dev/null 2>&1 || true
  docker create --name "$ID-web" --network "$ID" -e SITE_PASSWORD="$2" -p 127.0.0.1::80 -p 127.0.0.1::443 \
    -v "$TMP/html:/usr/share/nginx/html:ro" -v "$TMP/certs:/etc/nginx/certs:ro" "$IMAGE" >/dev/null
  mkdir -p "$TMP/snippets" && cp infra/nginx/{app-locations,http-common,server-common,api-proxy,backend-headers}.conf "$TMP/snippets/"
  docker cp -q "$TMP/snippets" "$ID-web:/etc/nginx/" >/dev/null
  docker cp -q "infra/nginx/$1" "$ID-web:/etc/nginx/conf.d/default.conf" >/dev/null
  docker cp -q infra/nginx/40-site-auth.sh "$ID-web:/docker-entrypoint.d/40-site-auth.sh" >/dev/null
  docker start "$ID-web" >/dev/null
  HTTP=http://$(docker port "$ID-web" 80/tcp | head -1)
  HTTPS=https://$(docker port "$ID-web" 443/tcp | head -1)
  for _ in $(seq 50); do curl -s -o /dev/null "$HTTP/" && return; sleep 0.2; done
  docker logs "$ID-web" >&2; exit 1
}
code() { curl -sk -o /dev/null -w '%{http_code}' "$@"; }
head_of() { local h=$1; shift; curl -sk -D - -o /dev/null "$@" | tr -d '\r' | awk -F': ' -v h="$h" 'tolower($1)==h{print $2}'; }
burst() { # 网址 次数 → 429 的个数
  seq "$2" | xargs -P 40 -I{} curl -sk -o /dev/null -w '%{http_code}\n' "$1" | grep -c 429 || true
}
headers() { # 网址
  ok "nosniff $1" "$(head_of x-content-type-options "$1")" nosniff
  ok "frame $1" "$(head_of x-frame-options "$1")" SAMEORIGIN
  ok "referrer $1" "$(head_of referrer-policy "$1")" same-origin
  ok "csp $1" "$(head_of content-security-policy "$1")" "frame-ancestors 'self'; object-src 'none'; base-uri 'self'"
  ok "不显示版本 $1" "$(head_of server "$1")" nginx
}

MARK=S48MARKER0123456789
quiet() { # 名称：日志里没有标记和来源地址
  local log; log=$(docker logs "$ID-web" 2>&1)
  ok "$1：日志里没有凭证" "$(grep -c "$MARK" <<<"$log" || true)" 0
  ok "$1：日志里没有来源地址" "$(grep -E '" [0-9]{3} |client:' <<<"$log" | grep -cF "$GATEWAY" || true)" 0
}
logged() { # 名称 正则：访问日志里有这一行
  ok "$1" "$(docker logs "$ID-web" 2>&1 | grep -cE "$2" | sed 's/^[1-9][0-9]*$/有/')" 有
}
GATEWAY=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "$ID")

echo "HTTP 入口"
start default.conf ""
for _ in $(seq 50); do [ "$(code "$HTTP/health")" = 200 ] && break; sleep 0.2; done
got=$(curl -s -H 'X-Forwarded-For: 9.9.9.9' "$HTTP/api/v1/x" | python3 -c 'import json,sys; print(json.load(sys.stdin)["x-forwarded-for"])')
case "$got" in *9.9.9.9*|"") ok "伪造的来源地址被丢弃" "$got" "Nginx 看到的地址" ;; *) echo "  通过 伪造的来源地址被丢弃" ;; esac
headers "$HTTP/m/app.js"; headers "$HTTP/api/v1/x"
ok "JS 压缩" "$(head_of content-encoding -H 'Accept-Encoding: gzip' "$HTTP/m/app.js")" gzip
ok "接口压缩" "$(head_of content-encoding -H 'Accept-Encoding: gzip' "$HTTP/api/v1/x")" gzip
ok "事件流不压缩" "$(head_of content-encoding -H 'Accept-Encoding: gzip' "$HTTP/api/v1/plt/stream")" ""
ok "健康检查不限流" "$(burst "$HTTP/health" 400)" 0
ok "支付回调不限流" "$(burst "$HTTP/api/v1/txn/callbacks/wechat" 400)" 0
ok "静态文件不限流" "$(burst "$HTTP/m/app.js" 400)" 0
ok "接口正常用量不限流" "$(burst "$HTTP/api/v1/x" 150)" 0
sleep 4
[ "$(burst "$HTTP/api/v1/x" 1500)" -gt 0 ] && echo "  通过 接口限流" || ok "接口限流" 0 "有 429"
[ "$(burst "$HTTP/api/v1/iam/admin-login/password" 150)" -gt 0 ] && echo "  通过 登录限流" || ok "登录限流" 0 "有 429"
body=$(for _ in $(seq 60); do curl -s "$HTTP/api/v1/iam/admin-login/password" & done | grep -o '{"code":"CORE_RATE_LIMITED"[^}]*}}' | head -1 || true; wait)
ok "限流返回统一错误格式" "$(printf '%s' "$body" | python3 -c 'import json,sys; print(json.load(sys.stdin)["code"])' 2>/dev/null || true)" CORE_RATE_LIMITED

echo "日志不留凭证和来源地址（S48）"
for u in /t/$MARK "/p/$MARK?x=$MARK" /g/$MARK /t/${MARK}%0Ax "/api/v1/txn/pay/$MARK/coupon?x=$MARK" /api/v1/ses/tables/$MARK //api/v1/str/tags/$MARK; do
  curl -s -o /dev/null -H "Referer: http://x/$MARK" "$HTTP$u"
done
burst "$HTTP/api/v1/txn/pay/$MARK" 1500 >/dev/null
logged "短链接有遮住的路径" '"GET /t/\*" 302 .* req=[0-9a-f]{32}'
logged "接口有遮住的路径、状态、请求编号" '"GET /api/v1/txn/pay/\*" 200 .* req=[0-9a-f]{32} upstream=200'
logged "限流有记录" '"GET /api/v1/txn/pay/\*" 429 .* limit=REJECTED'
sleep 4
ok "后端断开时返回错误" "$(code "$HTTP/api/v1/txn/pay/$MARK?drop=1&x=$MARK")" 502
logged "后端断开有记录" '"GET /api/v1/txn/pay/\*" 502 .* upstream=502'
quiet "HTTP 入口"

echo "站点密码"
start default.conf secret-1
ok "没有密码打不开页面" "$(code "$HTTP/m/")" 401
ok "没有 Cookie 不能用接口" "$(code "$HTTP/api/v1/x")" 401
curl -s -u boardgame:secret-1 -c "$TMP/jar" -o /dev/null "$HTTP/m/"
ok "输密码后可以用接口" "$(code -b "$TMP/jar" "$HTTP/api/v1/x")" 200
ok "健康检查不用密码" "$(code "$HTTP/health")" 200
ok "支付回调不用密码" "$(code "$HTTP/api/v1/txn/callbacks/wechat")" 200

echo "HTTPS 入口"
start tls.conf ""
ok "HTTP 跳转" "$(code "$HTTP/m/")" 301
code "$HTTP/p/$MARK" >/dev/null; code "$HTTPS/p/$MARK" >/dev/null; code "$HTTPS/api/v1/txn/pay/$MARK?x=$MARK" >/dev/null
quiet "HTTPS 入口"
headers "$HTTPS/m/app.js"
ok "HSTS" "$(head_of strict-transport-security "$HTTPS/m/app.js")" "max-age=31536000"
ok "转发协议" "$(curl -sk "$HTTPS/api/v1/x" | python3 -c 'import json,sys; print(json.load(sys.stdin)["x-forwarded-proto"])')" https

[ $fail = 0 ] && echo "Nginx 检查全部通过" || exit 1
