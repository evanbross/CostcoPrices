<!--
  Copyright (c) 2026 ZombieTech LLC. All rights reserved.

  SPDX-License-Identifier: PolyForm-Strict-1.0.0
  See LICENSE in the project root for the full terms.

  Licensing inquiries: license@zombietech.biz
-->
<!-- ai: claude-sonnet-5-5 | 2026-12-20 -->
# Server Runbook

How to run CostcoPrices on the always-on Ubuntu box and reach it from a phone over
Tailscale. The app runs as a Docker container bound to `127.0.0.1:8765`; `tailscale serve`
puts HTTPS in front of it, reachable only from your tailnet.

```
phone --Tailscale--> tailscale serve (HTTPS :443) --> 127.0.0.1:8765 --> container
                                                                          |
                                                      Neon Postgres (internet, TLS)
```

Placeholders used below: `<user>` is your Linux login on the server, and `appserver` is its
hostname. Commands marked **(server)** run on the Ubuntu box, **(sapling)** on your Windows
dev machine.

**Tip:** run commands one at a time. Some terminals mangle long multi-line pastes (a line gets
split, or text lands in the wrong place), so this runbook avoids heredocs (`<<EOF`), which wait
forever if the closing `EOF` arrives indented.

Contents: [1 Base system](#1-base-system) · [2 Docker](#2-docker) · [3 Tailscale](#3-tailscale) ·
[4 Get the code](#4-get-the-code) · [5 Secrets](#5-secrets) · [6 First start](#6-first-start) ·
[7 Move your data](#7-move-your-data) · [8 Expose and use it](#8-expose-and-use-it) ·
[9 Backups](#9-backups) · [10 Deploying changes](#10-deploying-changes) ·
[11 Operations](#11-operations) · [12 Verification checklist](#12-verification-checklist) ·
[13 Troubleshooting](#13-troubleshooting) · [14 Adding another app](#14-adding-another-app)

---

## 1. Base system

**(server)** Use a supported Ubuntu Server LTS (24.04 or newer). 20.04 no longer receives
security updates.

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y unattended-upgrades curl ca-certificates git
sudo dpkg-reconfigure -plow unattended-upgrades      # choose "Yes"
```

BIOS (needs a monitor once): set **power on after AC power loss**, and disable any sleep or
power-saving mode, so the box comes back by itself after an outage.

### SSH hardening

Copy your key from sapling (PowerShell), then confirm key login works **before** disabling
passwords:

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub | ssh <user>@appserver "mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys"
```

Create `/etc/ssh/sshd_config.d/10-hardening.conf`:

```bash
printf 'PasswordAuthentication no\nPermitRootLogin no\n' | sudo tee /etc/ssh/sshd_config.d/10-hardening.conf
```

Then `sudo systemctl restart ssh`. Keep your existing session open and test a second login
before closing it.

### Firewall (do this after step 3 works)

Docker publishes only to `127.0.0.1` here, so it is not exposed regardless, but a firewall is a
second layer. Allow the Tailscale interface and SSH from your home network only (adjust the
subnet), and **keep the LAN SSH rule**: if Tailscale ever breaks, it is your way back in
without a monitor.

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow in on tailscale0
sudo ufw allow from 192.168.0.0/16 to any port 22 proto tcp
sudo ufw enable
```

## 2. Docker

**(server)** Install Docker Engine from Docker's own apt repository (the Ubuntu `docker.io`
package lags behind). These are the official steps; compare against
<https://docs.docker.com/engine/install/ubuntu/> in case they have changed.

```bash
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Cap container log size **before the first start** (the default is unbounded and would
eventually fill the 128 GB disk). This writes `/etc/docker/daemon.json`:

```bash
echo '{"log-driver":"local","log-opts":{"max-size":"10m","max-file":"3"}}' | sudo tee /etc/docker/daemon.json
sudo systemctl restart docker
sudo usermod -aG docker $USER     # then fully log out and SSH back in (a new session is required)
docker run --rm hello-world
```

Membership of the `docker` group is effectively root on the box. That is acceptable for a
single-user server; just don't add other users to it.

## 3. Tailscale

**(server)**

```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
```

Open the login URL it prints and approve the machine. Then in the Tailscale admin console
(<https://login.tailscale.com/admin>):

1. **DNS** page: make sure **MagicDNS** is on and **HTTPS Certificates** are enabled. Without
   this, `tailscale serve` cannot get a certificate.
2. **Machines** page: for this server, **Disable key expiry**, otherwise it drops off your
   tailnet after about 180 days and the phone loses the app.

Note the machine's full name (`appserver.<tailnet>.ts.net`); it is the app's URL. Install the
Tailscale app on your Android phone and sign in to the same account.

## 4. Get the code

The server pulls from GitLab with a **read-only deploy key**, so a compromised server cannot
push to your repository.

**(server)**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/costco_deploy -N "" -C "appserver deploy key"
cat ~/.ssh/costco_deploy.pub
```

In GitLab: the project's **Settings → Repository → Deploy keys**, add that public key, and
leave **Grant write permissions** unticked. Then:

```bash
printf 'Host gitlab.com\n    IdentityFile ~/.ssh/costco_deploy\n    IdentitiesOnly yes\n' >> ~/.ssh/config && chmod 600 ~/.ssh/config
ssh -T git@gitlab.com
mkdir -p ~/apps && cd ~/apps && git clone git@gitlab.com:EvanRoss/costcoprices.git
cd ~/apps/costcoprices && git branch --show-current
```

Run the `ssh -T` test **on the server**, not on your dev machine. Confirm GitLab's host key
fingerprint against GitLab's docs before answering `yes`; a "Welcome to GitLab" message means
the key works. The key must be added as a *deploy key* with write permission unticked, not as
a user SSH key.

`deploy.ps1` checks out whichever branch you deploy, so the clone's starting branch does not
matter.

## 5. Secrets

**(server)** Create `~/apps/costcoprices/.env` (never committed; `.gitignore` covers it). The
first command is chained with `&&` so nothing is written if the `cd` fails, and the API key is
read silently so it never shows on screen or in shell history. Run these one at a time:

```bash
cd ~/apps/costcoprices && umask 077 && printf 'APP_ACCESS_TOKEN=%s\n' "$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")" > .env
read -rsp "Anthropic API key: " K
printf 'ANTHROPIC_API_KEY=%s\n' "$K" >> .env
unset K
cut -d= -f1 .env        # prints variable names only; expect both
ls -l .env              # expect -rw-------
```

**(sapling, Git Bash)** Add the Neon connection values. They are copied straight from your
local `backend/.env` over SSH, so the password never appears on screen or in chat. `tr -d '\r'`
removes Windows line endings, which would otherwise corrupt the password on the server:

```bash
grep -E '^POSTGRES_' backend/.env | tr -d '\r' | ssh <user>@appserver 'cat >> ~/apps/costcoprices/.env'
```

**(server)** Check the names only (expect `APP_ACCESS_TOKEN`, `ANTHROPIC_API_KEY` and the
`POSTGRES_*` names):

```bash
cut -d= -f1 ~/apps/costcoprices/.env
```

`POSTGRES_HOST` must be the **pooled** Neon host (its name contains `-pooler`) and a bare
hostname with no `/database` or port; the app refuses to start otherwise. Migrations and
`backup.sh` derive the direct host from it on their own.

`APP_ACCESS_TOKEN` is the password you type on the phone. Read it once with
`grep APP_ACCESS_TOKEN .env`, save it in your password manager, and don't paste it into chats
or tickets. `docker compose` refuses to start if any of these variables is missing.

## 6. First start

**(server)**

```bash
cd ~/apps/costcoprices
docker compose up -d --build
docker compose ps                               # STATUS should become "healthy"
curl -s http://127.0.0.1:8765/api/health        # {"status":"ok","version":"x.y.z"}
```

The container runs `alembic upgrade head` against Neon on every start, so the schema is always
current. The first start needs internet access to Neon and may take a second longer if Neon's
compute was asleep.

## 7. Your data lives in Neon

There is nothing to copy to the server: the database is Neon Postgres, and the server, sapling
and your phone all use the same one. Move your existing SQLite data into it **once**, from
sapling:

```powershell
cd F:\Evan-F\Projects\CostcoPrices\backend
uv run alembic upgrade head
uv run python -m app.maintenance.sqlite_to_postgres --dry-run
uv run python -m app.maintenance.sqlite_to_postgres
```

The dry run copies and verifies everything, then rolls back. The real run is a single
transaction that checks row counts and the sum of every price column before it commits, and
it refuses to write into a database that already has data, so it cannot double-import.

Because sapling's `backend/.env` also points at Neon, local development changes the same
data the phone sees. Set `DATABASE_BACKEND=sqlite` there for an isolated offline database.

**Switching a server that previously ran SQLite:** after the first successful Neon deploy the
old `costcoprices_costco_data` Docker volume is unused. Keep it a week as a fallback, then
remove it with `docker volume rm costcoprices_costco_data`.

## 8. Expose and use it

**(server)**

```bash
sudo tailscale serve --bg --https=443 http://127.0.0.1:8765
tailscale serve status
```

Flag syntax has changed between Tailscale releases; `tailscale serve --help` is the
authority if that command is rejected. `--bg` makes it persist across reboots.

On the phone (with Tailscale connected): open `https://appserver.<tailnet>.ts.net`, enter the
access token, then Chrome menu → **Add to Home screen**. The page footer shows the running
version (`v0.2.0`).

This is `serve` (your tailnet only), never `funnel` (public internet). Don't enable Funnel for
this app.

## 9. Backups

Neon keeps its own short point-in-time history, which is the fastest way to undo a recent
mistake (Neon console, **Backups / Restore**; how far back depends on your plan). That is not
an independent copy, so also keep dumps you control: nightly on the box, and one pulled to
sapling.

**(server)** `scripts/backup.sh` runs `pg_dump` from a pinned `postgres:18` image (Neon runs
18 and Ubuntu 24.04 ships 16, and `pg_dump` must not be older than the server), reads the
connection details from the app's `.env`, checks the dump can be read back, and keeps 14
days in `~/backups/costcoprices`. The first run downloads the image.

```bash
chmod +x ~/apps/costcoprices/scripts/backup.sh
mkdir -p ~/backups/costcoprices
~/apps/costcoprices/scripts/backup.sh          # run once by hand; expect "backup ok: ..."
crontab -e
```

Add this line to the crontab:

```
15 3 * * * /home/<user>/apps/costcoprices/scripts/backup.sh >> /home/<user>/backups/costcoprices/backup.log 2>&1
```

**(sapling)** `scripts/pull_backups.ps1` copies any dumps sapling doesn't have into
`F:\Backups\costcoprices` (checking each by size), keeps 30 days, and exits non-zero if the
server is unreachable or its newest dump is over 36 hours old, so a dead nightly job shows up
as a failed task instead of silence. It needs key-based SSH with the key loaded in the Windows
ssh-agent. Run it once by hand, then register it as a daily 04:00 task (runs only while you are
logged in, and catches up at the next logon if the PC was off):

```powershell
.\scripts\pull_backups.ps1 -Server <user>@appserver

$a = New-ScheduledTaskAction -Execute (Get-Command pwsh).Source -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File F:\Evan-F\Projects\CostcoPrices\scripts\pull_backups.ps1 -Server <user>@appserver"
$t = New-ScheduledTaskTrigger -Daily -At 4:00AM
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
Register-ScheduledTask -TaskName "CostcoPrices offsite backup pull" -Action $a -Trigger $t -Settings $s -Force
```

### Restore

Restoring overwrites the live database, so stop the app first, and consider restoring into a
new Neon branch (console, **Branches**) and pointing `POSTGRES_HOST` at it instead of
overwriting production.

**(server)** Pick a file from `~/backups/costcoprices` (or the sapling copy, uploaded with
`scp`). The password is passed by variable name, so it stays off the command line. Run these
one at a time:

```bash
cd ~/apps/costcoprices && docker compose stop
set -a && . ./.env && set +a
export PGHOST=$(echo "$POSTGRES_HOST" | sed 's/-pooler\././') PGDATABASE=$POSTGRES_DB PGUSER=$POSTGRES_USER PGPASSWORD=$POSTGRES_PASSWORD PGSSLMODE=require
docker run --rm -i -e PGHOST -e PGDATABASE -e PGUSER -e PGPASSWORD -e PGSSLMODE postgres:18 pg_restore --clean --if-exists --no-owner --exit-on-error < ~/backups/costcoprices/costco_prices-YYYYMMDDTHHMMSSZ.dump
docker compose start
```

Do a restore drill once so you know it works before you need it. The simplest safe drill is
the one above against a scratch Neon branch.

## 10. Deploying changes

**(sapling)** After committing and pushing your branch:

```powershell
$env:COSTCO_DEPLOY_SERVER = '<user>@appserver'    # or [Environment]::SetEnvironmentVariable(..., 'User')
.\deploy.ps1 -DryRun       # local checks only: clean tree, pushed, lockfile, version
.\deploy.ps1               # the real thing
```

`deploy.ps1` refuses to continue if the tree is dirty, the branch isn't pushed, or
`uv.lock` is stale. On the server it refuses to redeploy a version that is already running, so
**bump `version` in `backend/pyproject.toml`** (then `uv lock` and commit) before each deploy.
It then pulls, rebuilds, and waits up to 90 seconds for `/api/health` to report the new
version. If that fails it prints the container logs and the exact rollback command.

## 11. Operations

| Task | Command (on the server, in `~/apps/costcoprices`) |
|---|---|
| Status | `docker compose ps` |
| Live logs | `docker compose logs -f --tail 100` |
| Restart | `docker compose restart` |
| Rotate the access token | Edit `.env`, then `docker compose up -d` (recreates the container). Every device gets the login screen again. |
| Roll back a bad deploy | `git checkout <previous-sha> && docker compose up -d --build` |
| Free disk after many deploys | `docker image prune -f` (the deploy script already does this) |
| Check disk | `df -h /` and `docker system df` |

Reboots: containers restart by themselves (`restart: unless-stopped`) and Tailscale and
`tailscale serve` come back with the OS. Reboot occasionally after kernel updates:
`sudo reboot`.

## 12. Verification checklist

Run through this once after setup.

- [ ] **Not exposed to the LAN:** from another machine on your network,
      `curl http://<server-LAN-ip>:8765/api/health` fails to connect.
- [ ] **Auth enforced:** `curl https://appserver.<tailnet>.ts.net/api/items` returns 401;
      with `-H "Authorization: Bearer <token>"` it returns 200.
- [ ] **Phone works:** loads the URL over Tailscale, token accepted, a camera receipt photo
      uploads and parses (check a large photo too).
- [ ] **Reboot test:** `sudo reboot`; within a few minutes the phone can use the app again
      with no manual steps.
- [ ] **Backup works:** `backup.sh` ran, a file exists in `~/backups/costcoprices`, and a
      restore drill succeeded.
- [ ] **Deploy works:** bump the version, `.\deploy.ps1`, and the phone footer shows the new
      version.

## 13. Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `docker compose` says a required variable is missing | `.env` is missing `ANTHROPIC_API_KEY`, `APP_ACCESS_TOKEN` or a `POSTGRES_*` value (step 5). |
| `permission denied` talking to the Docker socket | Not in the `docker` group yet; log out and back in after `usermod`. |
| Container loops with `failed to resolve host` | `POSTGRES_HOST` has extra text such as `/neondb` glued on; it must be the bare hostname (step 5). |
| `password authentication failed` | Wrong `POSTGRES_USER` or `POSTGRES_PASSWORD`; re-copy them from `backend/.env` (step 5), or reset the password in the Neon console. |
| First request after idle is slow | Neon scaled its compute to zero; it wakes on the first query (a second or so). Not an error. |
| Container restarts in a loop | `docker compose logs --tail 50`; usually a bad `.env` value or a failed migration. |
| `tailscale serve` errors about certificates | Enable HTTPS Certificates and MagicDNS in the admin console (step 3). |
| Phone shows the login screen after a deploy | You rotated the token, or the server's `.env` changed. Enter the current token. |
| Phone can't reach the URL | Tailscale off on the phone, server offline, or its key expired (step 3: disable key expiry). |
| `deploy.ps1` exit "SSH failed" | Wrong host/user, Tailscale not connected on sapling, or key login not set up (step 1). |
| `deploy.ps1` says version already running | Bump `version` in `backend/pyproject.toml`, `uv lock`, commit, push, or pass `-AllowSameVersion`. |
| `git pull` on the server is denied | Deploy key missing or not added to the GitLab project (step 4). |

## 14. Adding another app

Give each app its own directory, compose project, volume and `.env`, its own host port bound
to `127.0.0.1` (8766, 8767, ...), and its own access token. Expose each with its own HTTPS
port. `tailscale serve` (tailnet-only) accepts any HTTPS port, verified with 8444 on the
server; the 443/8443/10000 restriction applies only to the public Funnel mode, which is never
used here. Convention: CostcoPrices on 443 for a clean URL, every other app on the same number
as its loopback port:

```bash
sudo tailscale serve --bg --https=8766 http://127.0.0.1:8766
```

Check what is exposed with `tailscale serve status`. If you ever want hostnames instead of port
numbers, Tailscale Services or a reverse proxy can be added later without changing the apps.
