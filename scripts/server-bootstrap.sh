#!/usr/bin/env bash
# One-time setup of a server that already runs Docker (FR-PLAT-09, FR-PLAT-10). As root:
#   server-bootstrap.sh <public key file> <app host> <admin host> [<intranet ip:port>]
# The last argument is for a shared server, where another web server forwards to us
# (compose.behind-proxy.yaml). DATA_DIR (default /opt/mrp) may name a directory on another disk
# for the backups. Running it again changes nothing that exists.
#
# Creates the user mrp-deploy, /opt/mrp with a random .env, and the daily backup. Touches no
# firewall, no SSH setting, and nothing of another system on the server.
set -euo pipefail

key="${1:?usage: server-bootstrap.sh <public key file> <app host> <admin host> [<intranet ip:port>]}"
app_host="${2:?app host}"
admin_host="${3:?admin host}"
bind="${4:-}"
dir=/opt/mrp
user=mrp-deploy
[ "$(id -u)" -eq 0 ] || { echo "run as root" >&2; exit 1; }
[ -s "$key" ] || { echo "public key file $key is empty or missing" >&2; exit 1; }
docker compose version

echo "== user $user"
id "$user" >/dev/null 2>&1 || useradd --create-home --shell /bin/bash "$user"
passwd --lock "$user" >/dev/null # no password: this key only
usermod --append --groups docker "$user"
install -d -m 700 -o "$user" -g "$user" "/home/$user/.ssh"
# restrict: commands and file copies, but no tunnels into the server's network
printf 'restrict %s\n' "$(cat "$key")" >"/home/$user/.ssh/authorized_keys"
chown "$user:$user" "/home/$user/.ssh/authorized_keys"
chmod 600 "/home/$user/.ssh/authorized_keys"

echo "== $dir"
install -d -m 700 -o "$user" -g "$user" "$dir" "$dir/secrets"
if [ -n "${DATA_DIR:-}" ] && [ ! -e "$dir/backups" ]; then
  install -d -m 700 -o "$user" -g "$user" "$DATA_DIR" "$DATA_DIR/backups"
  ln -s "$DATA_DIR/backups" "$dir/backups"
fi
[ -e "$dir/backups" ] || install -d -m 700 -o "$user" -g "$user" "$dir/backups"
if [ ! -f "$dir/.env" ]; then
  (
    umask 077
    {
      for name in POSTGRES_PASSWORD DB_PASSWORD DB_MIGRATE_PASSWORD DB_DISPATCHER_PASSWORD \
        DB_AUTH_PASSWORD; do
        echo "$name=$(openssl rand -hex 24)"
      done
      echo "APP_HOST=$app_host"
      echo "ADMIN_HOST=$admin_host"
      if [ -n "$bind" ]; then
        echo "COMPOSE_FILE=compose.yaml:compose.behind-proxy.yaml"
        echo "BIND_ADDRESS=$bind"
      fi
      # set to 0 when secrets/oss-backup.env is filled in
      echo "BACKUP_LOCAL_ONLY=1"
    } >"$dir/.env"
  )
  chown "$user:$user" "$dir/.env"
  echo "created $dir/.env with random passwords"
fi

echo "== daily backup"
cat >/etc/systemd/system/mrp-backup.service <<UNIT
[Unit]
Description=MRP daily database backup (FR-PLAT-10)
After=docker.service
Requires=docker.service
ConditionPathExists=$dir/compose.yaml

[Service]
Type=oneshot
User=$user
WorkingDirectory=$dir
ExecStart=/usr/bin/docker compose run --rm mrp-backup
UNIT
cat >/etc/systemd/system/mrp-backup.timer <<'UNIT'
[Unit]
Description=Run the MRP database backup every day at 03:30 Bangkok time

[Timer]
OnCalendar=*-*-* 03:30:00 Asia/Bangkok
Persistent=true

[Install]
WantedBy=timers.target
UNIT
systemctl daemon-reload
systemctl enable --now mrp-backup.timer
echo "== done; now run the Deploy workflow"
