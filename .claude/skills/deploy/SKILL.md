---
name: deploy
description: Deploy skillsprout to its production VPS (https://skillsprout.pebblestack.us). Use this whenever asked to deploy, ship, push live, or update the production/hosted version of this app. Do not improvise the deploy steps - this skill has the exact working recipe and the gotchas below are easy to get wrong on a fresh attempt.
---

# Deploying skillsprout

Production runs on a shared $6/mo DigitalOcean droplet (`159.89.141.194`,
alias `family-apps-vps` in `~/.ssh/config`) alongside the finance-ledger
app. Caddy reverse-proxies both, terminates TLS, and gates everything behind
a shared HTTP Basic Auth passcode. Each app's backend runs as its own
systemd service bound to `127.0.0.1` only - never exposed directly.

## Deploying a change

```bash
./deploy.sh
```

This builds the frontend locally (Vite - light enough that building on the
server would probably be fine, but `deploy.sh` builds locally anyway for
consistency with finance-ledger's script, which genuinely can't build
server-side - see that repo's `deploy` skill), rsyncs the build output to
the server, then over SSH: `git pull`s the backend, reinstalls any changed
Python deps, and restarts the systemd service with a retry loop that fails
loudly if the backend doesn't come back up healthy within 15s (a flat
`sleep 2` was tried first and flaked - `uvicorn`'s actual startup can take
just over 2s on this droplet).

Run it from the repo root. It assumes `~/.ssh/config` already has the
`family-apps-vps` host alias set up.

## The `.env` (ANTHROPIC_API_KEY) is never touched by deploy.sh

`/home/deploy/apps/skillsprout/backend/.env` on the server holds the real
`ANTHROPIC_API_KEY`, set directly by SSHing in - it was never pasted through
chat and `deploy.sh` never reads, writes, or overwrites it. If generation/
grading suddenly stops working after a deploy, that file itself is not
the first place to suspect; check `sudo journalctl -u skillsprout-backend`
for the actual error first.

## Gotcha: `/home/deploy`'s permissions block Caddy by default

Caddy runs as its own `caddy` system user (not `deploy`), and `/home/deploy`
is `750` - group `deploy`, nothing for others. For Caddy's file server to
read the built frontend under `/home/deploy/apps/...`, the `caddy` user must
be a member of the `deploy` group (`sudo usermod -aG deploy caddy`, already
done on the current server). If a from-scratch rebuild of the server ever
drops this, static files will 403 even though HTTP Basic Auth passes - it
looks like an auth bug but isn't.

## Server access

SSH config (`~/.ssh/config`) has:
```
Host family-apps-vps
    HostName 159.89.141.194
    User deploy
    IdentityFile ~/.ssh/family_apps_vps
    IdentitiesOnly yes
```
The `deploy` user has passwordless sudo. The server's own git remote for
this repo uses a dedicated GitHub deploy key scoped only to this repo (SSH
alias `github-skillsprout` in the *server's* `~/.ssh/config`) - deploy keys
must be globally unique per key, so this is a different key from
finance-ledger's.

## Changing the shared passcode

Both apps share one HTTP Basic Auth passcode. SSH in and run (keeps the
plaintext out of chat/shell history):

```bash
ssh -t family-apps-vps 'read -s -p "New passcode: " pass && echo && hash=$(caddy hash-password --plaintext "$pass") && sudo sed -i "/^\s*family /s|family .*|family $hash|" /etc/caddy/Caddyfile && sudo systemctl reload caddy && echo done'
```

## Verifying a deploy

```bash
curl -s -o /dev/null -w "%{http_code}\n" https://skillsprout.pebblestack.us   # expect 401 (no creds)
```
Real verification is opening the URL in a browser with the real passcode
and confirming the real settings/daily set load - `deploy.sh`'s own health
check only confirms the backend process is up on `127.0.0.1`, not that
Caddy/TLS/auth are still wired correctly end to end.
