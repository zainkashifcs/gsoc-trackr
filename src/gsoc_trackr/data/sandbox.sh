#!/usr/bin/env bash
# Build untrusted code where it can do no harm. Needs root and systemd, on Linux or inside WSL 2.
#
#   sandbox.sh create  ID SIZE_MB
#   sandbox.sh run     ID fetch|build SECONDS MEMORY_MB COMMAND
#   sandbox.sh destroy ID
#
# COMMAND is the argument list, each item ended by a NUL byte, in base64. No shell on the host ever parses it.
# The last line printed by `run` is "[sandbox] RESULT CODE", where RESULT is systemd's own verdict.
#
# Each box is its own file system in a file of fixed size, so filling it cannot fill the host. The command
# runs as a system user without a home, sees no Windows drives, no other user's files, no host services and
# no private network addresses. The build stage has no network at all.
set -euo pipefail
ROOT=/var/lib/gsoc-trackr-sandbox
WHO=gsoctrackr
die() { echo "sandbox: $1" >&2; exit 64; }
[ "$(id -u)" = 0 ] || die "needs root"
[ "$(ps -p 1 -o comm=)" = systemd ] || die "needs systemd as process 1"
action=${1:-}; id=${2:-}
[[ "$id" =~ ^[a-z0-9][a-z0-9-]{0,60}$ ]] || die "bad box name"
image=$ROOT/$id.img; box=$ROOT/$id

create() {
  [[ "$1" =~ ^[0-9]+$ ]] && [ "$1" -ge 64 ] || die "bad size"
  [ -e "$image" ] && die "box exists"
  id "$WHO" >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin "$WHO"
  mkdir -p "$box"; chmod 711 "$ROOT"
  truncate -s "${1}M" "$image"; chmod 600 "$image"
  mkfs.ext4 -q -m 0 -E lazy_itable_init=1 "$image"
  mount -o loop,nosuid,nodev "$image" "$box"
  mkdir -p "$box/home" "$box/tmp"
  chown -R "$WHO:$WHO" "$box"; chmod 700 "$box"
}

run() {
  local stage=$1 seconds=$2 memory=$3 command unit code=0
  [[ "$4" =~ ^[A-Za-z0-9+/=]+$ ]] || die "bad command encoding"
  mapfile -d '' -t command < <(base64 -d <<<"$4")
  [ "${#command[@]}" -gt 0 ] || die "empty command"
  [[ "$seconds" =~ ^[0-9]+$ && "$memory" =~ ^[0-9]+$ ]] || die "bad limits"
  mountpoint -q "$box" || die "no such box"
  local props=(
    -p User=$WHO -p Group=$WHO
    -p ProtectSystem=strict -p ProtectHome=yes -p PrivateTmp=yes -p PrivateDevices=yes -p PrivateIPC=yes
    -p ProtectProc=invisible -p ProcSubset=pid -p ProtectKernelTunables=yes -p ProtectKernelModules=yes
    -p ProtectKernelLogs=yes -p ProtectControlGroups=yes -p ProtectClock=yes -p ProtectHostname=yes
    -p NoNewPrivileges=yes -p CapabilityBoundingSet= -p RestrictSUIDSGID=yes -p LockPersonality=yes
    -p RestrictNamespaces=yes -p "SystemCallFilter=~@mount @reboot @swap @module @raw-io @clock"
    -p SystemCallErrorNumber=EPERM -p KeyringMode=private
    -p "InaccessiblePaths=-/run/WSL -/init -/run/user -/run/dbus -/run/systemd/private -/run/docker.sock"
    -p "TemporaryFileSystem=/mnt:ro /media:ro /var/lib:ro /srv:ro"
    -p "BindPaths=$box:/work" -p WorkingDirectory=/work
    -p "MemoryMax=${memory}M" -p MemorySwapMax=0 -p TasksMax=1024 -p "RuntimeMaxSec=$seconds"
    -p LimitCORE=0 -p TimeoutStopSec=5 -p OOMPolicy=kill
  )
  case "$stage" in
    build) props+=(-p PrivateNetwork=yes -p "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6") ;;
    fetch)
      local dns; dns=$(awk '/^nameserver/{print $2; exit}' /etc/resolv.conf)
      cp -L /etc/resolv.conf "$ROOT/resolv.conf"; chmod 644 "$ROOT/resolv.conf"
      props+=(
        -p "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK"
        -p "BindReadOnlyPaths=$ROOT/resolv.conf:/etc/resolv.conf"
        -p "IPAddressDeny=127.0.0.0/8 ::1/128 169.254.0.0/16 fe80::/10 fc00::/7 224.0.0.0/4 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10"
        -p "IPAddressAllow=$dns"
      ) ;;
    *) die "stage is fetch or build" ;;
  esac
  unit=gsoc-trackr-$id-$$.service
  # A clean environment: nothing from the caller, so no token can leak in.
  systemd-run --quiet --wait --pipe --expand-environment=no --unit="$unit" "${props[@]}" \
    /usr/bin/env -i HOME=/work/home TMPDIR=/work/tmp LANG=C.UTF-8 TERM=dumb CI=1 \
    PATH=/work/tools/bin:/usr/local/bin:/usr/bin:/bin "${command[@]}" </dev/null 2>&1 || code=$?
  local result=success
  if [ "$code" != 0 ]; then
    result=$(systemctl show -p Result --value "$unit" 2>/dev/null || echo unknown)
    systemctl reset-failed "$unit" 2>/dev/null || true
  fi
  printf '\n[sandbox] %s %s\n' "$result" "$code"
}

destroy() {
  mountpoint -q "$box" && umount -l "$box"
  rm -f "$image"; rmdir "$box" 2>/dev/null || true
}

case "$action" in
  create) create "${3:-}" ;;
  run) shift 2; run "$@" ;;
  destroy) destroy ;;
  *) die "unknown action" ;;
esac
