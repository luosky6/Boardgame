#!/bin/sh
# 站点密码（S11 spec §9.2，open-questions 85）：设置了 SITE_PASSWORD 时启用。
#
# - 页面（/m/、/admin/、标签跳转等）用 HTTP Basic 认证；通过后 /m/、/admin/ 的响应下发 Cookie bg_site；
# - 接口（/api/、/docs）不用 Basic（前端的 Authorization 头放的是后台令牌），改为检查 bg_site；
# - /health、/ready、支付回调豁免（app-locations.conf）；
# - Cookie 值由用户名和密码派生，改密码后旧 Cookie 失效；转发到后端前去掉 Basic 头。
#
# 生成两个文件：site-gate-http.conf（http 级 map）和 site-auth.conf（server 级认证）。
# 镜像构建时以"不启用"运行一次，保证文件存在。
set -eu
dir=/etc/nginx/snippets
users=/etc/nginx/site.htpasswd
mkdir -p "$dir"

common='# Cookie 值是 64 位十六进制，默认的 map 哈希桶放不下
map_hash_bucket_size 128;
# 转发到后端时去掉站点密码的 Basic 头（不让站点密码进入后端）
map $http_authorization $backend_auth {
    ~*^basic  "";
    default   $http_authorization;
}'

if [ -z "${SITE_PASSWORD:-}" ]; then
  printf '%s\nmap $cookie_bg_site $site_gate_ok { default 1; }\nmap $uri $site_cookie { default ""; }\n' \
    "$common" > "$dir/site-gate-http.conf"
  : > "$dir/site-auth.conf"
  rm -f "$users"
  exit 0
fi

user="${SITE_USER:-boardgame}"
# Nginx 的密码文件以冒号分隔字段；配置里用双引号包值
case "$user" in
  *:*|*'"'*|"") echo "40-site-auth.sh: SITE_USER 不能为空，不能含冒号或双引号" >&2; exit 1 ;;
esac
case "$SITE_PASSWORD" in
  *:*) echo "40-site-auth.sh: SITE_PASSWORD 不能含冒号" >&2; exit 1 ;;
esac
case "$user$SITE_PASSWORD" in
  *"
"*) echo "40-site-auth.sh: SITE_USER / SITE_PASSWORD 不能含换行" >&2; exit 1 ;;
esac

token=$(printf 'boardgame-site:%s:%s' "$user" "$SITE_PASSWORD" | sha256sum | cut -d' ' -f1)

umask 077
printf '%s:{PLAIN}%s\n' "$user" "$SITE_PASSWORD" > "$users"
chown nginx "$users"
umask 022
cat > "$dir/site-gate-http.conf" <<CONF
$common
map \$cookie_bg_site \$site_gate_ok {
    "$token" 1;
    default 0;
}
map \$uri \$site_cookie {
    ~^/(m|admin)/ "bg_site=$token; Path=/; HttpOnly; SameSite=Lax";
    default "";
}
CONF
cat > "$dir/site-auth.conf" <<CONF
auth_basic "Boardgame staging";
auth_basic_user_file $users;
add_header Set-Cookie \$site_cookie;
CONF
echo "40-site-auth.sh: 已启用站点密码（用户 $user）"
