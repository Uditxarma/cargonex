# Deploying CARGONEX on an Azure VM

Single-VM layout:

```
Internet :443 ──► host Nginx (TLS, security headers, login rate limit)
                    ├─ /api/ ──► 127.0.0.1:8000 ──► backend container (Gunicorn/Uvicorn)
                    └─ /     ──► 127.0.0.1:8080 ──► frontend container (React build)
backend container ──► host.docker.internal:5432 ──► PostgreSQL on the host
```

| Component | Where it runs |
|---|---|
| Nginx | VM host (`apt install nginx`) |
| PostgreSQL 16 | VM host (`apt install postgresql`) |
| Backend API | Docker (`docker-compose.prod.yml`, service `backend`) |
| Frontend | Docker (`docker-compose.prod.yml`, service `frontend`) |
| Uploaded files | Docker named volume `storage` |

Set these once in your shell on the VM:

```bash
export DOMAIN=tms.example.com          # the app's public hostname
export ADMIN_EMAIL=you@example.com     # Let's Encrypt contact address
```

## 1. Azure VM and network

1. Create an Ubuntu 24.04 LTS VM (e.g. `Standard_B2s` or larger), 30 GB+ Premium SSD,
   with a **static** public IP. Enable disk encryption (encryption at host or Azure Disk Encryption).
2. Network Security Group, inbound rules:
   - **443/tcp** from Any; **80/tcp** from Any (redirect to HTTPS and certificate renewal);
   - **22/tcp** from your own IP only (or use Azure Bastion and no port 22 at all);
   - **do not** open 5432, 8000 or 8080.
3. Point the DNS A record for `$DOMAIN` at the VM's public IP.
4. On the VM:

   ```bash
   sudo apt-get update
   sudo apt-get install -y docker.io docker-compose-v2 git nginx certbot postgresql postgresql-contrib ufw
   sudo usermod -aG docker $USER && newgrp docker
   ```

   Membership in the `docker` group is effectively root access. Give it to trusted operators only.

## 2. Host firewall (ufw)

```bash
sudo ufw default deny incoming
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow from <your-admin-ip> to any port 22 proto tcp
sudo ufw allow from 172.30.0.0/24 to any port 5432 proto tcp   # Docker app subnet -> PostgreSQL
sudo ufw enable
```

Docker publishes the app ports on `127.0.0.1` only, so they are never reachable from outside.

## 3. PostgreSQL on the host

Create a dedicated role and database (never use the `postgres` superuser from the app):

```bash
sudo -u postgres createuser --pwprompt cargonex
sudo -u postgres createdb --owner=cargonex cargonex
```

Let containers connect. Edit `/etc/postgresql/16/main/postgresql.conf`:

```conf
listen_addresses = '*'          # external access is still blocked by the NSG, ufw and pg_hba
password_encryption = scram-sha-256
```

Append to `/etc/postgresql/16/main/pg_hba.conf` (allow only the Compose subnet,
`DOCKER_APP_SUBNET`, default `172.30.0.0/24`):

```conf
host    cargonex    cargonex    172.30.0.0/24    scram-sha-256
```

```bash
sudo systemctl restart postgresql
```

If the VM's virtual network already uses `172.30.0.0/24`, choose another private range and
change it in `.env` (`DOCKER_APP_SUBNET`), `pg_hba.conf` and the ufw rule.

## 4. Get the code and write `.env`

```bash
git clone <your repo url> ~/cargonex && cd ~/cargonex
cp .env.example .env
chmod 600 .env
```

Edit `.env`:

- `DATABASE_URL=postgresql+psycopg://cargonex:<url-encoded-password>@host.docker.internal:5432/cargonex`
  (percent-encode `@ : / ? # %` etc. in the password);
- `JWT_SECRET` = output of `openssl rand -base64 48` (unique per environment);
- `FRONTEND_ORIGIN=https://$DOMAIN`;
- keep `APP_ENV=production` and `DOCS_ENABLED=false`.

## 5. HTTPS certificate and host Nginx

Get the certificate first (the HTTPS block refers to it). Ubuntu's default Nginx site is
still enabled at this point and answers the HTTP challenge on port 80:

```bash
sudo apt-get install -y python3-certbot-nginx
sudo certbot certonly --nginx -d $DOMAIN --agree-tos -m $ADMIN_EMAIL --non-interactive
```

`certonly` only obtains the certificate; it does not edit any Nginx config. Now install the site:

```bash
sudo cp deploy/proxy_params /etc/nginx/proxy_params_cargonex
sudo cp deploy/nginx.conf /etc/nginx/sites-available/cargonex
sudo sed -i "s/tms.example.com/$DOMAIN/g" /etc/nginx/sites-available/cargonex
sudo ln -sf /etc/nginx/sites-available/cargonex /etc/nginx/sites-enabled/cargonex
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t && sudo systemctl reload nginx
```

Renewal runs from certbot's systemd timer through the same nginx plugin. Reload Nginx after
each renewal so it picks up the new certificate:

```bash
printf '#!/bin/sh\nsystemctl reload nginx\n' | sudo tee /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
sudo certbot renew --dry-run
```

## 6. First deploy

```bash
cd ~/cargonex
docker compose -f docker-compose.prod.yml up -d --build
# Tables: either load db-setup.sql with psql, or let the app create the same schema:
docker compose -f docker-compose.prod.yml exec backend python -m app.cli init-db
# You, the platform owner. Client companies and their admins are then created in the app.
docker compose -f docker-compose.prod.yml exec backend python -m app.cli create-superadmin --email you@company.com --name "Your Name"
```

Check it:

```bash
curl -s http://127.0.0.1:8000/api/v1/health                 # {"status":"ok"} (backend direct)
curl -sI https://$DOMAIN/ | grep -iE 'strict-transport|x-content-type|x-frame|referrer-policy|content-security'
curl -s https://$DOMAIN/api/v1/health                         # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' https://$DOMAIN/api/docs   # 404 when DOCS_ENABLED=false
```

If the backend cannot reach the database, check from the container:

```bash
docker compose -f docker-compose.prod.yml exec backend python -c \
  "import socket; print(socket.gethostbyname('host.docker.internal'))"
sudo tail -n 50 /var/log/postgresql/postgresql-16-main.log
```

## 7. Updates

```bash
cd ~/cargonex && git pull
docker compose -f docker-compose.prod.yml up -d --build
```

If `deploy/nginx.conf` changed, re-copy it (step 5) and run `sudo nginx -t && sudo systemctl reload nginx`.

Backend dependencies are installed from the committed `backend/uv.lock` with frozen resolution.
When changing `backend/pyproject.toml`, regenerate and commit the lockfile with `uv lock`.

There are no automatic migrations. If an update changes `db-setup.sql`, apply the matching
`ALTER TABLE` statements to the database by hand before restarting (`init-db` only creates
missing tables, it never changes existing ones).

## 8. Backups and restore

Both the database and uploaded files live on this one VM, so back them up **off the VM**
(e.g. an Azure Storage account with soft delete) and test a restore.

Daily database dump (e.g. from cron):

```bash
sudo -u postgres pg_dump -Fc cargonex > /var/backups/cargonex-$(date +%F).dump
```

Uploaded files (named volume `storage`; the prefix is the Compose project name, usually `cargonex`):

```bash
docker run --rm -v cargonex_storage:/data -v /var/backups:/backup alpine \
  tar czf /backup/cargonex-storage-$(date +%F).tgz -C /data .
```

Copy both to off-VM storage (e.g. `azcopy`) and keep several generations. Also enable Azure
VM backup or disk snapshots.

Restore drills: restore into a **new, empty** database, verify it, then switch `DATABASE_URL`
and run `docker compose -f docker-compose.prod.yml up -d`. Never test a restore over the live database.

```bash
sudo -u postgres createdb --owner=cargonex cargonex_restore
sudo -u postgres pg_restore -d cargonex_restore /var/backups/cargonex-YYYY-MM-DD.dump
```

## Security checklist

- [ ] NSG: only 80/443 public; 22 limited to your IP (or Bastion); 5432/8000/8080 closed
- [ ] ufw enabled; 5432 allowed only from the Docker app subnet
- [ ] `pg_hba.conf` allows the `cargonex` role only from `DOCKER_APP_SUBNET`, with `scram-sha-256`
- [ ] `docker ps` shows ports as `127.0.0.1:8000->8000` and `127.0.0.1:8080->80` (never `0.0.0.0`)
- [ ] `DOCS_ENABLED=false`, `APP_ENV=production`, unique 32+ character `JWT_SECRET`, `.env` is `chmod 600`
- [ ] Nginx headers present (step 6 curl); `/api/v1/auth/login` is rate-limited (5/min per IP)
- [ ] Certificate renewal dry run passes
- [ ] Encrypted off-VM backups of the database and the `storage` volume, with a tested restore
