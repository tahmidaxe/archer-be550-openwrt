#!/usr/bin/env bash
# Test normal firmware operations in a disposable chroot with only loopback.
set -euo pipefail
qa="$(cd "$(dirname "$0")" && pwd)"
squashfs="$(realpath "$1")"
temp="$(mktemp -d /tmp/be550-arm64-smoke.XXXXXXXX)"
trap 'rm -rf "$temp"' EXIT
r="$temp/root"
unsquashfs -no-exit-code -processors 2 -d "$r" "$squashfs" > "$temp/extract.log" 2>&1
mkdir "$r/audit"
install -m 755 /usr/bin/qemu-aarch64-static "$r/audit/qemu"
cc -O2 -static -o "$r/audit/host-applet" "$qa/host-applet.c"
install -m 755 "$r/bin/busybox" "$r/audit/busybox"
for dev in null urandom random zero; do touch "$r/dev/$dev"; done

# The LuCI CGI shebang uses /usr/bin/env ucode. Let the host kernel launch it
# without registering a system-wide AArch64 interpreter.
mv "$r/usr/bin/ucode" "$r/audit/ucode-target"
cat > "$temp/ucode-forward.c" <<'C'
#include <stdio.h>
#include <unistd.h>

int
main(int argc, char **argv)
{
	char *args[argc + 2];
	args[0] = "/audit/qemu";
	args[1] = "/audit/ucode-target";
	for (int i = 1; i <= argc; i++)
		args[i + 1] = argv[i];
	execv(args[0], args);
	perror("firmware ucode");
	return 127;
}
C
gcc -O2 -static -Wall -Wextra -o "$r/usr/bin/ucode" "$temp/ucode-forward.c"
rm -f "$r/usr/bin/env" "$r/bin/ash" "$r/bin/sh"
ln -s /audit/host-applet "$r/usr/bin/env"
ln -s /audit/host-applet "$r/bin/ash"
ln -s /audit/host-applet "$r/bin/sh"
mv "$r/www/cgi-bin/luci" "$r/audit/luci.cgi"
cat > "$temp/cgi-forward.c" <<'C'
#include <stdio.h>
#include <unistd.h>
int main(void)
{
	execl("/audit/qemu", "/audit/qemu", "-0", "/usr/bin/ucode",
	    "/audit/ucode-target", "/audit/luci.cgi", (char *)NULL);
	perror("LuCI CGI");
	return 127;
}
C
gcc -O2 -static -Wall -Wextra -o "$r/www/cgi-bin/luci" "$temp/cgi-forward.c"

unshare -Urnmfp -- bash -s "$r" "$temp" <<'ISOLATED'
set -euo pipefail
r="$1"
temp="$2"
run() { /usr/sbin/chroot "$r" /audit/qemu "$@"; }
spawn() { exec /usr/sbin/chroot "$r" /audit/qemu "$@"; }
for dev in null urandom random zero; do mount --bind "/dev/$dev" "$r/dev/$dev"; done
mount -t proc proc "$r/proc"
ip link set lo up
test "$(ip -o link show | wc -l)" -eq 1
printf 'Network namespace contains only its loopback interface\n'
chmod 755 "$r/tmp"
run /bin/busybox mkdir -p /tmp/run/ubus /tmp/uci-config /var/lock /var/run

test "$(run /bin/busybox uname -m)" = aarch64
printf "config sample 'primary'\n\toption state 'initial'\n" > "$r/tmp/uci-config/audit"
run /sbin/uci -c /tmp/uci-config set audit.primary.state=ready
run /sbin/uci -c /tmp/uci-config commit audit
test "$(run /sbin/uci -c /tmp/uci-config get audit.primary.state)" = ready
sh -n "$r/etc/uci-defaults/98-be550-web"
# Procd applies these settings on first boot. Apply them to the isolated fixture.
run /sbin/uci set luci.main.mediaurlbase=/luci-static/be550
run /sbin/uci commit luci
printf 'BusyBox and UCI write/readback passed\n'
run /audit/ucode-target -e 'print(sprintf("ucode arithmetic: %d\n", 6 * 7));'
run /usr/sbin/dnsmasq --test --conf-file=/etc/dnsmasq.conf
run /usr/sbin/hostapd -v 2>&1 || test "$?" = 1

apk=
for candidate in /usr/bin/apk /sbin/apk /bin/apk; do
	[ ! -x "$r$candidate" ] || apk="$candidate"
done
test -n "$apk"
run "$apk" --version
run "$apk" --no-network --repositories-file /dev/null info -v > "$temp/apk-installed.txt"
grep -E '^(kernel|luci|uhttpd|kmod-ath1[12]k|apk-mbedtls)-' "$temp/apk-installed.txt" | head -24
grep -Fq 'uhttpd-2026.11.05~93b05e0b-r3' "$temp/apk-installed.txt"
printf 'APK read %s installed packages offline\n' "$(wc -l < "$temp/apk-installed.txt")"

key_pass="$(openssl rand -hex 16)"
pass_hash="$(printf '%s\n' "$key_pass" | openssl passwd -6 -stdin)"
python3 - "$r/etc/shadow" "$pass_hash" <<'PY'
from pathlib import Path
import sys
f = Path(sys.argv[1])
records = f.read_text().splitlines()
root = [line for line in records if line.startswith("root:")]
assert len(root) == 1
fields = root[0].split(":")
fields[1] = sys.argv[2]
f.write_text("\n".join(":".join(fields) if line == root[0] else line for line in records) + "\n")
PY

spawn /sbin/ubusd -s /var/run/ubus/ubus.sock > "$temp/ubusd.log" 2>&1 &
ubusd=$!
rpcd= web= sshd= board=
trap 'kill "$ubusd" ${rpcd:-} ${web:-} ${sshd:-} ${board:-} 2>/dev/null || true' EXIT
for count in $(seq 1 20); do
	[ -S "$r/tmp/run/ubus/ubus.sock" ] && break
	sleep 0.1
done
test -S "$r/tmp/run/ubus/ubus.sock" || { cat "$temp/ubusd.log"; exit 1; }
spawn /sbin/rpcd -s /var/run/ubus/ubus.sock > "$temp/rpcd.log" 2>&1 &
rpcd=$!
for retry in $(seq 1 30); do
	run /bin/ubus -s /var/run/ubus/ubus.sock list > "$temp/ubus.txt" 2>/dev/null || true
	grep -Fxq 'luci.vantage' "$temp/ubus.txt" && break
	sleep 0.1
done
grep -E '^(luci|luci-rpc|luci\.vantage|session|uci)$' "$temp/ubus.txt" || { cat "$temp/rpcd.log"; exit 1; }
grep -Fxq 'luci.vantage' "$temp/ubus.txt" || { cat "$temp/rpcd.log"; exit 1; }
data="$(printf '{"username":"root","password":"%s","timeout":30}' "$key_pass")"
run /bin/ubus -s /var/run/ubus/ubus.sock call session login "$data" > "$temp/session.json"
python3 - "$temp/session.json" <<'PY'
import json
from pathlib import Path
import sys
r = json.loads(Path(sys.argv[1]).read_bytes())
assert r["ubus_rpc_session"] != "0" * 32
assert r["data"]["username"] == "root"
print("LuCI RPC stack accepted temporary credentials inside the chroot")
PY

# procd normally exposes this data after a real board boot. Supply only the
# board identity as a fixture while exercising the real LuCI and RPC code.
cat > "$r/tmp/qa-system.uc" <<'UCODE'
import { connect } from 'ubus';
import { init, run } from 'uloop';
init();
const ubus = connect('/var/run/ubus/ubus.sock');
const board = ubus.publish('system', {
	board: {
		call: () => ({
			hostname: 'OpenWrt',
			model: 'TP-Link Archer BE550 v1',
			board_name: 'tplink,archer-be550-v1',
			kernel: '6.18.66',
			rootfs_type: 'squashfs',
			release: { distribution: 'OpenWrt', version: '25.12.6-be550-backport',
				description: 'OpenWrt 25.12.6-be550-backport', target: 'qualcommbe/ipq95xx' }
		})
	}
});
if (!board)
	die('Unable to publish the test board identity');
run();
UCODE
spawn /audit/ucode-target /tmp/qa-system.uc > "$temp/system-board.log" 2>&1 &
board=$!
for retry in $(seq 1 10); do
	if run /bin/ubus -s /var/run/ubus/ubus.sock call system board '{}' > "$temp/system-board.json" 2>/dev/null; then
		break
	fi
	sleep 0.1
done
grep -Fq 'tplink,archer-be550-v1' "$temp/system-board.json" || { cat "$temp/system-board.log"; exit 1; }

px5g=
for candidate in /usr/sbin/px5g /usr/bin/px5g /sbin/px5g; do
	[ ! -x "$r$candidate" ] || px5g="$candidate"
done
test -n "$px5g"
run "$px5g" selfsigned -der -days 1 -newkey ec -pkeyopt ec_paramgen_curve:P-384 \
	-keyout /tmp/local.key -out /tmp/local.crt -subj /CN=localhost \
	-addext extendedKeyUsage=serverAuth -addext subjectAltName=DNS:localhost >"$temp/px5g.log" 2>&1
openssl x509 -inform DER -in "$r/tmp/local.crt" -out "$temp/ca.pem"
openssl x509 -in "$temp/ca.pem" -noout -text | grep -E 'ASN1 OID: secp384r1|NIST CURVE: P-384'

spawn /usr/sbin/uhttpd -f -p 127.0.0.1:18888 -s 127.0.0.1:18443 -h /www -x /cgi-bin \
	-C /tmp/local.crt -K /tmp/local.key -u /ubus -U /var/run/ubus/ubus.sock > "$temp/uhttpd.log" 2>&1 &
web=$!
sleep 0.3
url='https://localhost:18443'
tls=(--noproxy '*' --resolve localhost:18443:127.0.0.1 --cacert "$temp/ca.pem" --max-time 8)
curl --noproxy '*' --max-time 8 -fsS http://127.0.0.1:18888/ -o "$temp/index.http"
curl "${tls[@]}" -fsS "$url/" -o "$temp/index.https"
cmp "$r/www/index.html" "$temp/index.http"
cmp "$temp/index.http" "$temp/index.https"
curl "${tls[@]}" -fsS "$url/luci-static/resources/luci.js" -o "$temp/luci.js"
printf 'HTTP and trusted HTTPS served the same LuCI landing page, JavaScript %s bytes\n' "$(wc -c < "$temp/luci.js")"
status="$(curl "${tls[@]}" -sS -w '%{http_code}' "$url/cgi-bin/luci/" -o "$temp/luci-login.html")"
if [ "$status" != 403 ] || ! grep -q 'name="luci_password"' "$temp/luci-login.html" ||
	! grep -q 'name="luci_remember"' "$temp/luci-login.html"; then
	printf 'Unexpected LuCI login response: %s (%s bytes)\n' "$status" "$(wc -c < "$temp/luci-login.html")"
	sed -n '63,77p' "$temp/luci-login.html" | cut -c 1-220
	exit 1
fi
printf 'LuCI CGI served its login form using the synthetic board identity\n'
plain_status="$(curl --noproxy '*' --max-time 8 -sS -w '%{http_code}' \
	http://127.0.0.1:18888/cgi-bin/luci/ -o "$temp/luci-login-http.html")"
test "$plain_status" = 403
if grep -q 'name="luci_remember"' "$temp/luci-login-http.html"; then
	echo 'Remember Me was displayed over HTTP' >&2
	exit 1
fi
status="$(curl "${tls[@]}" -sS -w '%{http_code}' --cookie-jar "$temp/login-cookies" \
	--data-urlencode 'luci_username=root' --data-urlencode "luci_password=$key_pass" \
	"$url/cgi-bin/luci/" -o "$temp/luci-post.html")"
case "$status" in 301|302|303) ;; *) printf 'Unexpected LuCI login POST status: %s\n' "$status"; exit 1 ;; esac
grep -Fq sysauth_https "$temp/login-cookies"
awk '$6 == "sysauth_https" { if ($4 != "TRUE" || $5 != 0) exit 1; found = 1 } END { if (!found) exit 1 }' \
	"$temp/login-cookies"
curl "${tls[@]}" --location --max-redirs 3 --cookie "$temp/login-cookies" -fsS \
	"$url/cgi-bin/luci/" -o "$temp/luci-authenticated.html"
grep -Fq 'luci-static/resources/luci.js' "$temp/luci-authenticated.html"
grep -Fq 'be550/dashboard' "$temp/luci-authenticated.html"
printf 'LuCI authenticated the temporary account and served its administration page over HTTPS\n'

status="$(curl "${tls[@]}" -sS -w '%{http_code}' --cookie-jar "$temp/remembered" \
	--dump-header "$temp/remembered-headers" --data-urlencode 'luci_username=root' \
	--data-urlencode "luci_password=$key_pass" --data-urlencode 'luci_remember=1' \
	"$url/cgi-bin/luci/" -o /dev/null)"
case "$status" in 301|302|303) ;; *) printf 'Unexpected remembered login status: %s\n' "$status"; exit 1 ;; esac
grep -Eqi '^Set-Cookie: sysauth_https=.*SameSite=Strict; HttpOnly; Secure; Max-Age=34560000' \
	"$temp/remembered-headers"
curl "${tls[@]}" --location --max-redirs 3 --cookie "$temp/remembered" -fsS \
	"$url/cgi-bin/luci/admin/status" -o "$temp/luci-status.html"
grep -Fq 'System Details' "$temp/luci-status.html"
curl "${tls[@]}" --cookie "$temp/remembered" -fsS "$url/cgi-bin/luci/admin/logout" -o /dev/null
expired="$(curl "${tls[@]}" --cookie "$temp/remembered" -sS -w '%{http_code}' \
	"$url/cgi-bin/luci/admin/dashboard" -o "$temp/luci-logged-out.html")"
test "$expired" = 403
grep -q 'name="luci_password"' "$temp/luci-logged-out.html"
printf 'Remember Me is HTTPS-only, persists when selected, and logout invalidates the session\n'

run /usr/bin/dropbearkey -t ed25519 -f /tmp/qa-ssh-key > "$temp/dropbearkey.log" 2>&1
spawn /usr/sbin/dropbear -F -E -s -r /tmp/qa-ssh-key -p 127.0.0.1:22222 > "$temp/dropbear.log" 2>&1 &
sshd=$!
sleep 0.25
ssh-keyscan -T 4 -t ed25519 -p 22222 127.0.0.1 > "$temp/known_hosts"
test -s "$temp/known_hosts"
printf 'Dropbear negotiated an SSH connection through Ed25519 host-key exchange\n'
ISOLATED
