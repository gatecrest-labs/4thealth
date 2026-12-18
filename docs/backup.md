# Backup and Restore Guide

Backups are managed through the 4THealth admin panel: **Admin → Backup**.

From there you can:
- Set the backup directory and see whether the backup passwords are set
- Create a one-time backup (saved to the server and downloaded to your browser)
- Configure FTP/SFTP/SCP remote transfer
- Schedule recurring backups (daily, weekly, or custom day combinations)

Archives are AES-256 encrypted ZIPs named `SERVERNAME-BACKUP_YYYY-MM-DD_HHmm.zip`.
The last 20 archives are kept locally; older ones are pruned automatically.

> **Important:** Store the ZIP password (`BACKUP_ZIP_PASSWORD`) in a separate secrets manager
> or offline vault too. If it is lost, all existing backups become permanently unrecoverable.

**Encryption scope:** AES-256 encryption protects archives in transit and on the remote
FTP/SFTP/SCP server. It does not protect against a local server compromise — `.env`
(containing the password) lives on the same server as the archives.

---

## In-app backup passwords live in .env

**Admin → Backup** uses two passwords, and both are read from `.env`:

| Variable | Used for |
|---|---|
| `BACKUP_ZIP_PASSWORD` | Encrypts each backup ZIP (AES-256). **Run now** and scheduled backups stop with a message until it is set. Keep a copy offline: a backup can't be opened without it. |
| `BACKUP_REMOTE_PASSWORD` | Signs in to the FTP, SFTP or SCP server that backups are sent to. |

```bash
# /opt/4thealth/.env
BACKUP_ZIP_PASSWORD='your-zip-password'
BACKUP_REMOTE_PASSWORD='your-server-password'
```

Restart 4THealth after you change `.env` (`sudo systemctl restart 4thealth`; for Docker, `docker compose up -d`). The Backup tab shows whether each one is set; it never shows or accepts the values. Use passwords without `'`, `\` or `${`: depending on how 4THealth is started (systemd, Docker or directly), `.env` can read those characters differently, and a ZIP password that is read differently can't open its backups.

### Upgrading an install that already has backup passwords

Older versions saved both passwords in `backup_config.json`. After upgrading, backups keep working with those saved values, but the Backup tab shows a warning and won't save settings until they are moved. Move them once:

```bash
cd /opt/4thealth
sudo -u 4thealth /usr/local/bin/uv run python scripts/migrate_backup_passwords.py --dry-run   # shows what it would do
sudo -u 4thealth /usr/local/bin/uv run python scripts/migrate_backup_passwords.py
sudo systemctl restart 4thealth
```

Adjust the user and path to your install.

The script adds `BACKUP_ZIP_PASSWORD` and `BACKUP_REMOTE_PASSWORD` to `.env` (keeping any value already there), then removes both from `backup_config.json`. It keeps no plain-text copy and never prints a password. If a password can't be stored in `.env` unchanged, it changes nothing and says which one; set a new password and add it by hand. You can also do the move by hand: add the two lines above, restart, then click **Save** on the Backup tab, which drops the old values from `backup_config.json`.

**Docker:** the image doesn't include `scripts/`, and `docker-compose.yml` doesn't mount `backup_config.json`, so add the two lines to the `.env` next to `docker-compose.yml` by hand and run `docker compose up -d` (a plain `restart` doesn't re-read `.env`).

---

## SFTP and SCP: trusted host keys

For SFTP and SCP the app only connects to a server whose SSH host key it already trusts, so a backup (and the server password) is never sent to an impostor server. A missing or changed key fails the transfer, and **Test connection** says which host to add. FTP is unchanged (and still sends the password in clear text; prefer SFTP).

Trusted keys come from the system `known_hosts` of the account the app runs as and from the app's own file, `ssh_known_hosts` in the project root (or the path in `BACKUP_SSH_KNOWN_HOSTS`). To add a server:

```bash
# On the 4THealth host, as the service account
ssh-keyscan -p 22 backup.example.com > /tmp/backup-key
ssh-keygen -lf /tmp/backup-key          # compare with the fingerprint from the server's owner
cat /tmp/backup-key >> /opt/4thealth/ssh_known_hosts
```

Check the fingerprint against the server itself (for example `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` run there) before you add it: `ssh-keyscan` alone does not prove you reached the right server. When a server's key changes on purpose, remove its old line and add the new one. Back up `ssh_known_hosts` with the rest of the runtime files.

**Docker:** mount the file into the container (for example `- ./ssh_known_hosts:/app/ssh_known_hosts:ro` under `volumes:`) or set `BACKUP_SSH_KNOWN_HOSTS` to a path that is mounted.

Before this check existed, SFTP/SCP transfers accepted any host key. After upgrading, add each existing SFTP/SCP target's key, or its scheduled transfers will fail.

---

## Pre-provisioning the backup directory (Linux)

The app user (`4thealth`) cannot create `/var/backups/4thealth/` automatically.
Run this once during initial setup (or add to `ExecStartPre` in the systemd unit):

```bash
sudo mkdir -p /var/backups/4thealth
sudo chown 4thealth:4thealth /var/backups/4thealth
sudo chmod 750 /var/backups/4thealth
```

---

## Restore on a New Server

These steps assume you have a backup archive from one of the procedures above.

### Step 0 — Decrypt the backup archive

The archive is an AES-256 encrypted ZIP. Decrypt it with 7-Zip (Windows/Linux GUI),
`unzip` with password, or `pyzipper`:

```bash
# Using pyzipper (Python)
python3 -c "
import pyzipper, sys
with pyzipper.AESZipFile(sys.argv[1]) as zf:
    zf.setpassword(input('Password: ').encode())
    zf.extractall('restore-out')
" 4thealth-backup-SERVERNAME-BACKUP_2026-08-10_0200.zip
```

Or with 7-Zip:
```bash
7z x SERVERNAME-BACKUP_2026-08-10_0200.zip -obackup-out
# Enter password when prompted
```

### Step 1 — Set up the new server (restore-out folder contents)

Follow the full deployment guide for your target platform:

- **Linux:** [deployment.md](deployment.md) through Phase 2.4 (stop before creating users — `users.json` will be restored from backup).
- **Docker:** [../container.md](../container.md) through the image pull / build step.

### Step 2 — Transfer the backup archive

```bash
# From the old server or a file share
scp /root/4thealth-backup-<date>.tar.gz user@new-server:/tmp/
```

### Step 3 — Restore files (Linux)

```bash
ARCHIVE="/tmp/4thealth-backup-<date>.tar.gz"

# Extract app-level files into /opt/4thealth
sudo tar -xzf "$ARCHIVE" \
  --strip-components=0 \
  -C /opt/4thealth \
  --exclude='etc'

# Restore systemd and nginx configs (paths are absolute inside the archive)
sudo tar -xzf "$ARCHIVE" \
  etc/systemd/system/4thealth.service \
  etc/nginx/conf.d/4thealth.conf \
  -C / 2>/dev/null || true

# Fix ownership
sudo chown -R 4thealth:4thealth /opt/4thealth
sudo chmod 600 /opt/4thealth/certs/key.pem
sudo chmod 600 /opt/4thealth/.env

# Reload and start
sudo systemctl daemon-reload
sudo systemctl enable 4thealth
sudo systemctl restart 4thealth
sudo nginx -t && sudo systemctl restart nginx
```

### Step 3 — Restore files (Docker)

```bash
APP_DIR="/opt/4thealth"   # wherever docker-compose.yml lives
ARCHIVE="/tmp/4thealth-backup-<date>.tar.gz"

# Extract everything into the app directory
tar -xzf "$ARCHIVE" -C "$APP_DIR"

# Fix permissions on secrets
chmod 600 "$APP_DIR/.env"
chmod 600 "$APP_DIR/certs/key.pem"

# Start the container
docker compose -f "$APP_DIR/docker-compose.yml" up -d
```

### Step 4 — Verify

```bash
# Linux
sudo systemctl status 4thealth
curl -sk https://localhost/login | grep -i 4thealth

# Docker
docker compose ps
curl -sk https://localhost:8100/login | grep -i 4thealth
```

Log in with an account from the restored `users.json` and confirm:

- The correct ADOMs appear in the ADOM selector
- Zone Policy tab loads data (confirms `policy_db.json` restored)
- Infrastructure tab shows devices (confirms `infra_targets.json` restored)
- Admin → Scheduled shows existing jobs (confirms `config_diff_jobs.json` / `device_review_jobs.json` restored)

---

## TLS Certificate Notes

| Cert type | Back up? | Notes |
|-----------|----------|-------|
| Self-signed (generated with `openssl req -x509`) | Yes | Back up both `cert.pem` and `key.pem` — cannot be reissued |
| Corporate / internal CA | Yes | The key cannot be re-exported; back up the key or re-request from your CA on restore |
| Let's Encrypt (`certbot`) | No | Skip — re-run `certbot` on the new server; cert auto-renews |

If you cannot recover a self-signed cert, generate a new one on the new server and re-add it to any browser trust stores or client systems that pinned the old cert:

```bash
sudo openssl req -x509 -newkey rsa:4096 -nodes \
  -keyout /opt/4thealth/certs/key.pem \
  -out /opt/4thealth/certs/cert.pem \
  -days 3650 \
  -subj "/CN=4thealth.yourdomain.com" \
  -addext "subjectAltName=DNS:4thealth.yourdomain.com,IP:<new-server-ip>"
sudo chown 4thealth:4thealth /opt/4thealth/certs/*.pem
sudo chmod 600 /opt/4thealth/certs/key.pem
```
