# Deploying HeatShield

This takes a fresh free VM to a public HTTPS address running the app, Postgres,
nightly backups and the alert job. It assumes you have never run a server
before. Budget about one hour. Everything here is free on Azure for Students.

What runs on the VM (all from [`docker-compose.yml`](../docker-compose.yml)):

| Container | What it does |
|---|---|
| `app` | The API, the web app and the alert job, in **one** process (see "Why one worker") |
| `db` | Postgres 16. Data lives in a Docker volume, so restarts and updates keep it |
| `backup` | Dumps the database every night at 02:30 IST into `backups/`, keeps 14 days |
| `caddy` | Gets a free HTTPS certificate and passes traffic to the app |

Database changes are applied automatically: the app runs its migrations
(`alembic upgrade head`) every time it starts.

## 1. Get a VM (roadmap task H3)

Use **Azure for Students**: sign up with your college email, no credit card.
It gives US$100 of credit for 12 months and never charges you; when the credit
or the year runs out, things just stop until you renew (free, once a year while
you are a student). Its free services include 750 hours a month (one VM running
all month) of each of the B1s, B2pts v2 and B2ats v2 sizes, so the VM itself
costs nothing. What can use credit is the public IP address (about US$3 to 4 a
month), well inside US$100 for the year. Check *Cost Management* in the portal
once a month.

1. Go to azure.microsoft.com/free/students → *Start free*, sign in with your
   college email, and verify it.
2. In portal.azure.com: *Virtual machines* → *Create* → *Azure virtual machine*.
3. **Basics** tab:
   - Subscription: *Azure for Students*. Resource group: *Create new* →
     `heatshield`.
   - Virtual machine name: `heatshield`.
   - Region: **(Asia Pacific) Malaysia West**. Student subscriptions may only
     use the regions in the "Allowed resource deployment regions" policy
     (Portal → Policy → Authoring → Assignments); on 10 Dec 2026 ours allowed
     East Asia, Malaysia West, Indonesia Central, UAE North and Korea Central,
     not India. Malaysia West offered B2ats_v2; UAE North had no usable size
     and Korea Central only the paid B2ts_v2.
   - Availability options: *No infrastructure redundancy required*. Security
     type: *Standard* (Trusted launch hides the B-series sizes).
   - Image: **Ubuntu Server 24.04 LTS - x64 Gen2**.
   - Size: *See all sizes* → **B2ats_v2** (2 vCPU, 1 GiB; free services). If it
     is not offered, use **B1s**.
   - Authentication: **SSH public key**. Username `azureuser`. Key source
     *Generate new key pair*, name `heatshield-key`.
   - Public inbound ports: *Allow selected ports* → tick **SSH (22), HTTP (80),
     HTTPS (443)**. This opens them in the VM's network security group (NSG).
4. **Disks** tab: OS disk type **Standard SSD**, size 64 GiB (also free).
5. *Review + create* → *Create*. When asked, **Download private key and create
   resource**. Keep `heatshield-key.pem` safe; it is the only way in, and Azure
   cannot show it again.
6. When it is ready, open the VM page and note the **Public IP address**.
7. Give it a free name: on the VM page click the public IP → *Configuration* →
   **DNS name label** `heatshield-mumbai` (any free name) → *Save*. The VM is
   now also `heatshield-mumbai.malaysiawest.cloudapp.azure.com`.

If you forgot to open 80 and 443 in step 3: VM page → *Networking* (or *Network
settings*) → *Create port rule* → *Inbound port rule*: destination port `80`,
protocol TCP, action Allow → *Add*. Do the same for `443`.

## 2. Log in and install Docker

From your laptop (Windows: PowerShell; Mac/Linux: Terminal), in the folder with
the key, replacing the IP:

```bash
chmod 400 heatshield-key.pem          # Mac/Linux only: ssh refuses an open key
ssh -i heatshield-key.pem azureuser@203.0.113.7
```

On Windows, if ssh says the key's permissions are too open, right-click the
file → Properties → Security → Advanced → *Disable inheritance* → remove every
user except yourself.

On the VM:

```bash
sudo apt-get update && sudo apt-get -y upgrade
curl -fsSL https://get.docker.com | sudo sh       # Docker's official installer
sudo usermod -aG docker "$USER"                   # use docker without sudo
```

The VM has only 1 GiB of memory, which is not enough to build the web app. Add
2 GiB of swap (disk used as spare memory) once:

```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile
sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
exit                                              # log out and back in for the docker group
```

Azure's Ubuntu image has no extra firewall: the NSG rules from step 1 are all
that is needed.

## 3. Pick an address

Caddy needs a name that points at the VM's IP. Three free choices:

- **Azure DNS name (step 1.7)**:
  `heatshield-mumbai.malaysiawest.cloudapp.azure.com`. Check it with
  `getent hosts <name>` on the VM before starting Caddy: on 10 Dec 2026 our
  label did not resolve, so the live site uses sslip.io instead.

- **sslip.io (no account, what the live site uses)**: `203-0-113-7.sslip.io` (your IP with dashes) already
  points at `203.0.113.7`. Nothing to set up.
- **DuckDNS (free account, nicer name)**: sign in at duckdns.org, create
  `yourname.duckdns.org`, and set its IP to the VM's IP.

A paid domain can replace either later; only `HEATSHIELD_DOMAIN` changes.

## 4. Get the code and settings

On the VM:

```bash
git clone https://github.com/jinayrshah/heatshield.git
cd heatshield
mkdir -p backups
cp .env.example .env
openssl rand -hex 24          # copy the output: this is the database password
nano .env
```

In `.env`, set at least:

```
POSTGRES_PASSWORD=<the output of openssl rand -hex 24>
HEATSHIELD_DOMAIN=heatshield-mumbai.malaysiawest.cloudapp.azure.com
HEATSHIELD_SAMPLE_DATA=0
```

and, when you have them, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_BOT_USERNAME` and
`OPERATOR_TELEGRAM_CHAT_ID` (step 7). Leave `DATABASE_URL` as it is: the
compose file replaces it with the Postgres address. `.env` holds secrets; it
stays on the VM and is never committed.

## 5. Start it

```bash
docker compose up -d --build       # first build takes a few minutes
docker compose ps                  # all four should be "running"; app "healthy"
docker compose logs -f app         # Ctrl+C to stop following
```

Open `https://<your HEATSHIELD_DOMAIN>` in a browser. The first visit can take
up to a minute while Caddy gets the certificate.

## 6. Smoke test with live data

Run these from your laptop and paste the output into the A3 pull request
(replace the domain):

```bash
D=https://heatshield-mumbai.malaysiawest.cloudapp.azure.com
curl -s "$D/api/health"
curl -s "$D/api/forecast?lat=19.07&lon=72.88&workload=heavy&days=1" | head -c 400; echo
curl -s "$D/api/geocode?q=Kurla" | head -c 300; echo
curl -s "$D/api/water?lat=19.07&lon=72.88" | head -c 300; echo
```

In the browser: the map shows streets (OpenFreeMap), sign-up works, and
**Alerts → Send me today's alert now** arrives in the inbox (and on Telegram once
connected).

## 7. Monitoring (UptimeRobot, free)

`/api/health` answers **HTTP 503** when the alert job has had no successful run
for 75 minutes, so an outside monitor notices a stuck job, not only a dead
server.

1. Sign up at uptimerobot.com (free plan).
2. *New monitor* → HTTP(s) → URL `https://<domain>/api/health` (the free plan checks with HEAD, which the endpoint answers), interval 5
   minutes. Add your email (and the UptimeRobot app if you like) as the alert
   contact.
3. Set `OPERATOR_TELEGRAM_CHAT_ID` in `.env` to your own Telegram chat id, so
   the app also messages you when a job run fails. Then `docker compose up -d`.

To prove it works (a "done when" check for A3): stop the job on purpose with
`HEATSHIELD_SCHEDULER=0` in `.env`, run `docker compose up -d`, wait about 80
minutes and confirm UptimeRobot reports the site down. Set it back to `1` and
`docker compose up -d` again.

## 8. Backups and restore

Backups appear in `~/heatshield/backups/` every night. To make one now:

```bash
docker compose run --rm backup now
ls -lh backups/
```

They are on the same VM, so also copy one off now and then (from your laptop):

```bash
scp -i heatshield-key.pem azureuser@203.0.113.7:heatshield/backups/heatshield-*.dump .
```

**Restore** (tested; do it once on purpose so you know it works):

```bash
scripts/restore.sh backups/heatshield-20261201-2100.dump
```

It stops the app, saves the current database to
`backups/before-restore-*.dump` (so a wrong restore can be undone), replaces the
data with the dump, and starts the app again.

## 9. Updating

**From GitHub (recommended)**: Actions tab → **Deploy** → *Run workflow*. It
connects to the VM, makes a backup, pulls `main`, rebuilds and restarts, then
waits for the app to answer. One-time setup, in the repository's *Settings →
Secrets and variables → Actions* (the owner, `jinayrshah`, has to do this or
give you admin rights):

| Secret | Value |
|---|---|
| `DEPLOY_HOST` | The VM's IP |
| `DEPLOY_USER` | `azureuser` |
| `DEPLOY_SSH_KEY` | A private key made just for deploys (below) |
| `DEPLOY_KNOWN_HOSTS` | Output of `ssh-keyscan <VM IP>` from your laptop |

Make the deploy key on your laptop and allow it on the VM:

```bash
ssh-keygen -t ed25519 -N "" -f heatshield-deploy -C heatshield-deploy
ssh-copy-id -f -i heatshield-deploy.pub -o 'IdentityFile heatshield-key.pem' azureuser@203.0.113.7
# paste the contents of the file heatshield-deploy (no .pub) into DEPLOY_SSH_KEY
```

The workflow uses a GitHub *environment* called `production`; GitHub creates it
on the first run, and you can add a required reviewer there if you want a
second person to approve each deploy.

**By hand** from your laptop: `DEPLOY_HOST=203.0.113.7 DEPLOY_USER=azureuser scripts/deploy.sh`.

## 10. Telegram webhook

Once the Telegram bot token (and `TELEGRAM_WEBHOOK_SECRET`) is in `.env`, point
Telegram at the server instead of polling. The steps are in the README's
"Telegram bot" section; the webhook URL is
`https://<domain>/api/telegram/webhook/<TELEGRAM_WEBHOOK_SECRET>`.

## Why one worker

The alert job runs inside the web process. Every extra uvicorn worker would
start its own copy of the job, and two copies race to send the same alert. The
database's unique key (user, kind, day, slot) stops a second row, but not two
workers both sending before either has saved. So the Dockerfile runs
`--workers 1`, and the compose file runs one `app` container. Do not scale
`app` up; one process easily handles this project's traffic. If it ever needs
more, move the job into its own container first.

## Useful commands

```bash
docker compose ps                         # what is running
docker compose logs --tail 100 app        # recent app log
docker compose restart app                # restart the app only
docker compose exec db psql -U heatshield # database shell (\dt lists tables, \q quits)
docker compose down                       # stop everything (data is kept)
```

Never run `docker compose down -v`: `-v` deletes the database volume.

## When something is wrong

| Symptom | Check |
|---|---|
| Browser cannot connect at all | Ports 80 and 443 open in the VM's NSG (step 1); `docker compose ps` shows caddy running |
| Certificate error | The name in `HEATSHIELD_DOMAIN` must point at this VM's IP; `docker compose logs caddy` |
| `app` keeps restarting | `docker compose logs app`; usually a typo in `.env` |
| `/api/health` is 503 | The alert job has not succeeded for 75 minutes: `docker compose logs app` for "tick" errors (often Open-Meteo unreachable) |
| Map is plain beige | OpenFreeMap was unreachable, so the map fell back to OpenStreetMap raster tiles |

## Operator page and privacy contact (A5)

On the **server** (`azureuser@heatshield:~/heatshield$`), add two lines to `.env`
without showing the token on screen:

```bash
read -rsp "Admin token: " T && echo "ADMIN_TOKEN=$T" >> .env && unset T; echo
echo "HEATSHIELD_CONTACT_EMAIL=<an address you read>" >> .env
docker compose up -d
```

Make the token long and random, for example `openssl rand -hex 24` (run it, copy
it into a password manager, then paste it at the prompt). Open
`https://<site>/#/admin` and paste the token there. The token is kept only for
that browser tab.

## Browser notifications (B2)

On the **server** (`azureuser@heatshield:~/heatshield$`), after updating:

```bash
docker compose exec -T app python -m scripts.vapid_keys >> .env
docker compose up -d --force-recreate app
```

This writes `VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` into `.env` without
showing them. Do it once: new keys make every browser subscribe again.

To check on an Android phone: open the site in Chrome, go to **My alerts**,
press **Turn on notifications**, allow, then **Send me today's alert now**. A
notification should appear even with Chrome closed.

iPhone: Safari allows web notifications only for a site added to the Home
Screen (iOS 16.4 or later). Share, Add to Home Screen, open it from there.
