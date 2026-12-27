#!/usr/bin/env bash
# Run one command from a third-party tool inside a locked-down systemd scope (WSL or Linux, root).
#
#   competitor-run.sh <name> [--no-net] [--loopback] [--time SECONDS] [--mem SIZE] -- command...
#
# The command sees: a private 0700 workspace mounted at /work (HOME=/work/home), read-only uv/node
# under /opt/tools, no Windows drives, no WSL interop, no other user's home, no private-network or
# loopback access, no GitHub token. State persists per <name> between runs.
set -euo pipefail
ROOT=/var/lib/gsoc-radar
name=$1; shift
net=1; loop=0; time=600; mem=2G
while [ "${1:-}" != "--" ]; do
  case "$1" in
    --no-net) net=0; shift ;;
    --loopback) loop=1; shift ;;
    --time) time=$2; shift 2 ;;
    --mem) mem=$2; shift 2 ;;
    *) echo "unknown option $1" >&2; exit 64 ;;
  esac
done
shift
[[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "bad name" >&2; exit 64; }
work=$ROOT/work/$name
id gsocradar >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin gsocradar
mkdir -p "$work/home" "$work/tmp"
chown gsocradar:gsocradar "$work" "$work/home" "$work/tmp"; chmod 700 "$work"
dns=$(awk '/^nameserver/{print $2; exit}' /etc/resolv.conf)
cp -L /etc/resolv.conf $ROOT/resolv.conf; chmod 644 $ROOT/resolv.conf
props=(
  -p User=gsocradar -p Group=gsocradar
  -p ProtectSystem=strict -p ProtectHome=yes -p PrivateTmp=yes -p PrivateDevices=yes
  -p ProtectProc=invisible -p ProtectKernelTunables=yes -p ProtectKernelModules=yes
  -p ProtectControlGroups=yes -p ProtectClock=yes -p ProtectHostname=yes
  -p NoNewPrivileges=yes -p CapabilityBoundingSet= -p RestrictSUIDSGID=yes -p LockPersonality=yes
  -p "RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX AF_NETLINK"
  -p "InaccessiblePaths=/run/WSL /init -/run/user -/run/dbus -/run/systemd/private"
  -p "TemporaryFileSystem=/mnt:ro /var/lib:ro"
  -p "BindPaths=$work:/work" -p "BindReadOnlyPaths=$ROOT/tools:/opt/tools $ROOT/resolv.conf:/etc/resolv.conf"
  -p WorkingDirectory=/work
  -p "MemoryMax=$mem" -p MemorySwapMax=0 -p TasksMax=512 -p "RuntimeMaxSec=$time" -p LimitCORE=0
)
if [ "$net" = 0 ]; then props+=(-p PrivateNetwork=yes)
else props+=(-p "IPAddressDeny=$([ $loop = 1 ] || echo "127.0.0.0/8 ::1/128 ")169.254.0.0/16 fe80::/10 fc00::/7 224.0.0.0/4 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10" -p "IPAddressAllow=$dns"); fi
keep="HOME TMPDIR LANG TERM PATH"
if [ -n "${RADAR_COMPETITOR_TOKEN_FILE:-}" ]; then
  # A token without any scope. Every arm gets the same one, under each name the tools look for. It goes
  # through a file that only root can read, because arguments show up in every list of processes.
  mkdir -p -m 700 /run/gsoc-radar
  secret=$(mktemp /run/gsoc-radar/token.XXXXXX)
  trap 'rm -f "$secret"' EXIT
  value=$(tr -d '[:space:]' < "$RADAR_COMPETITOR_TOKEN_FILE")
  printf 'GITHUB_TOKEN=%s\nGSOC_RADAR_GITHUB_TOKEN=%s\n' "$value" "$value" > "$secret"
  unset value
  props+=(-p "EnvironmentFile=$secret")
  keep="$keep GITHUB_TOKEN GSOC_RADAR_GITHUB_TOKEN"
fi
# The command gets the variables in $keep and no other.
clean='keep=" $1 "; shift; for v in $(compgen -e); do [[ "$keep" == *" $v "* ]] || unset "$v"; done; exec "$@"'
# Without the last option systemd would replace variables inside the arguments itself.
systemd-run --quiet --wait --collect --pipe "${props[@]}" --expand-environment=no \
  -E HOME=/work/home -E TMPDIR=/work/tmp -E LANG=C.UTF-8 -E TERM=dumb \
  -E PATH=/work/home/.local/bin:/opt/tools:/opt/tools/node/bin:/usr/bin:/bin \
  /usr/bin/bash -c "$clean" sandbox "$keep" "$@"
