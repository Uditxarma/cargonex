# Deploying CARGONEX on AWS

Two separate environments, never mixed:

| | `prod` (internal, real data) | `demo` (presentations, fake data) |
|---|---|---|
| EC2 | t3.medium | t3.small |
| Database | RDS PostgreSQL 16 (private subnet) | Postgres container on the same EC2 (`--profile demo`) |
| Files | private S3 bucket `cargonex-prod-files` | private S3 bucket `cargonex-demo-files` (or local disk) |
| Who can reach it | office IPs / VPN only | public, for presentations |
| `APP_ENV` | `production` | `demo` |

Commands below use `prod`. For the demo, replace `prod` with `demo` and follow the notes marked **demo**.
Set these once in your shell:

```bash
export AWS_REGION=us-east-1
export ENV=prod
export DOMAIN=tms.example.com          # the app's hostname
export MAIL_DOMAIN=example.com         # the domain emails are sent from
```

## 1. Network and EC2

1. Use the default VPC or your own, with at least two private subnets (for RDS) and one public subnet (for EC2).
2. Security group `cargonex-$ENV-web`:
   - inbound **443** from the office IP(s) or VPN range only (**demo**: 443 and 80 from anywhere);
   - inbound 80 from the same sources (it only redirects to HTTPS);
   - **no port 22**. Shell access is through SSM Session Manager.
3. IAM role `cargonex-$ENV-ec2` attached to the instance, with:
   - `AmazonSSMManagedInstanceCore` (Session Manager and Parameter Store access);
   - an inline policy for the bucket and the parameters:

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       { "Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
         "Resource": "arn:aws:s3:::cargonex-prod-files/*" },
       { "Effect": "Allow", "Action": ["ssm:GetParametersByPath"],
         "Resource": "arn:aws:ssm:*:*:parameter/cargonex/prod" },
       { "Effect": "Allow", "Action": ["route53:ListHostedZones", "route53:GetChange",
         "route53:ChangeResourceRecordSets"], "Resource": "*" }
     ]
   }
   ```

   The Route 53 permissions let certbot prove domain ownership over DNS, so the server never needs to be open to the internet.
4. Launch Ubuntu 24.04 (or Amazon Linux 2023) with that role and security group, a 30 GB gp3 disk and an Elastic IP.
   Point `DOMAIN`'s A record at the Elastic IP in Route 53.
5. Connect with **Session Manager**: EC2 console → instance → Connect → Session Manager (or `aws ssm start-session --target i-...`).
   On the instance:

   ```bash
   sudo apt-get update && sudo apt-get install -y docker.io docker-compose-v2 git awscli certbot python3-certbot-dns-route53
   sudo usermod -aG docker ubuntu && newgrp docker
   ```

## 2. Database (prod: RDS)

```bash
aws rds create-db-subnet-group --db-subnet-group-name cargonex-prod \
  --db-subnet-group-description "CARGONEX private subnets" --subnet-ids subnet-aaa subnet-bbb

aws rds create-db-instance --db-instance-identifier cargonex-prod \
  --engine postgres --engine-version 16 --db-instance-class db.t4g.small \
  --allocated-storage 20 --storage-type gp3 --storage-encrypted \
  --master-username cargonex --manage-master-user-password \
  --db-name cargonex --db-subnet-group-name cargonex-prod \
  --vpc-security-group-ids sg-rds --no-publicly-accessible \
  --backup-retention-period 14 --deletion-protection
```

- Security group `sg-rds`: inbound 5432 **only from `cargonex-prod-web`**.
- `--manage-master-user-password` stores the password in Secrets Manager. Copy it into the `DATABASE_URL` parameter (step 5).
- Backups are kept for 14 days (the spec asks for 7 or more) and the storage is encrypted.

**demo**: skip RDS. Set `DEMO_DB_PASSWORD` and use
`DATABASE_URL=postgresql+psycopg://cargonex:<DEMO_DB_PASSWORD>@db:5432/cargonex`.

## 3. Files (S3)

```bash
aws s3api create-bucket --bucket cargonex-$ENV-files --region $AWS_REGION
# outside us-east-1 also add: --create-bucket-configuration LocationConstraint=$AWS_REGION
aws s3api put-public-access-block --bucket cargonex-$ENV-files \
  --public-access-block-configuration BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket cargonex-$ENV-files \
  --server-side-encryption-configuration '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"}}]}'
```

There are no access keys on the server. boto3 picks up the EC2 instance role on its own. Files are opened through
5-minute presigned links.

## 4. Email (SES)

1. SES console → Verified identities → Create identity → **Domain** = `$MAIL_DOMAIN`, with Easy DKIM (RSA 2048).
   If the domain is in Route 53, SES adds the three DKIM CNAMEs for you. Otherwise add them at your DNS host.
2. SPF: add or extend the TXT record on `$MAIL_DOMAIN`: `v=spf1 include:amazonses.com ~all`.
   For a custom MAIL FROM domain (recommended), set `mail.$MAIL_DOMAIN` in SES and add the MX and TXT records it shows.
3. Optionally add a DMARC TXT record on `_dmarc.$MAIL_DOMAIN`: `v=DMARC1; p=quarantine; rua=mailto:dmarc@$MAIL_DOMAIN`.
4. Request production access (SES starts in a sandbox that can only send to verified addresses).
5. SES → SMTP settings → Create SMTP credentials. Use the SMTP endpoint (`email-smtp.$AWS_REGION.amazonaws.com`, port 587) below.

Emails go out from `MAIL_FROM` (for example `dispatch@$MAIL_DOMAIN`), with the PDF attached and the sending user's own address as Reply-To.
Without `SMTP_HOST`, the app logs emails instead of sending them. This is handy for the demo.

## 5. Secrets (SSM Parameter Store)

One SecureString per variable under `/cargonex/$ENV/`. Use a **different `JWT_SECRET` per environment**.

```bash
put() { aws ssm put-parameter --type SecureString --overwrite --name "/cargonex/$ENV/$1" --value "$2"; }
put APP_ENV production                     # demo: demo
put DATABASE_URL 'postgresql+psycopg://cargonex:<password>@<rds-endpoint>:5432/cargonex'
put JWT_SECRET "$(openssl rand -base64 48)"
put ACCESS_TOKEN_MINUTES 15
put REFRESH_TOKEN_HOURS 8
put FRONTEND_ORIGIN "https://$DOMAIN"
put COOKIE_DOMAIN ''                       # blank = host-only cookie (recommended)
put STORAGE_BACKEND s3
put S3_BUCKET cargonex-$ENV-files
put AWS_REGION $AWS_REGION
put SMTP_HOST email-smtp.$AWS_REGION.amazonaws.com
put SMTP_PORT 587
put SMTP_USER '<ses smtp user>'
put SMTP_PASSWORD '<ses smtp password>'
put MAIL_FROM "dispatch@$MAIL_DOMAIN"
put DOCS_ENABLED false                     # hides /api/docs
put GOOGLE_MAPS_API_KEY ''                 # optional
put DOMAIN $DOMAIN
```

Empty values: Parameter Store does not accept an empty string, so leave those parameters out. The app's defaults are blank.

On the instance, write `.env` from Parameter Store. Run this before every start:

```bash
cd ~/cargonex
aws ssm get-parameters-by-path --path /cargonex/$ENV --with-decryption \
  --query 'Parameters[*].[Name,Value]' --output text \
  | while IFS=$'\t' read -r name value; do echo "${name##*/}=$value"; done > .env
chmod 600 .env
```

## 6. HTTPS certificate

```bash
sudo certbot certonly --dns-route53 -d $DOMAIN --agree-tos -m you@$MAIL_DOMAIN --non-interactive
```

The DNS challenge works even though port 443 is closed to the internet. Certbot installs a renewal timer. Reload Nginx after a renewal:

```bash
echo 'docker compose -f /home/ubuntu/cargonex/docker-compose.prod.yml exec nginx nginx -s reload' \
  | sudo tee /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh && sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh
```

(Alternative: put an ALB with an ACM certificate in front and let Nginx listen on 80 only.)

## 7. First deploy

```bash
git clone <your repo url> ~/cargonex && cd ~/cargonex
# write .env (step 5), then:
export DOMAIN=$(grep ^DOMAIN= .env | cut -d= -f2)
docker compose -f docker-compose.prod.yml up -d --build             # demo: add --profile demo
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
docker compose -f docker-compose.prod.yml exec backend python -m app.cli create-admin --email you@company.com --name "Your Name"
```

**demo** only: `docker compose -f docker-compose.prod.yml exec backend python -m app.cli seed-demo`
(it refuses to run unless `APP_ENV` is `demo` or `development`).

Check it:

```bash
curl -sI https://$DOMAIN/ | grep -iE 'strict-transport|x-content-type|x-frame|referrer-policy|content-security'
curl -s https://$DOMAIN/api/v1/health                      # {"status":"ok"}
curl -s -o /dev/null -w '%{http_code}\n' https://$DOMAIN/api/docs   # 404 when DOCS_ENABLED=false
```

## 8. Updates

Deployments are manual and SSH-free. Open a Session Manager shell, then:

```bash
cd ~/cargonex && git pull
# re-write .env (step 5) if parameters changed
docker compose -f docker-compose.prod.yml up -d --build
docker compose -f docker-compose.prod.yml exec backend alembic upgrade head
```

## 9. Restoring a backup

RDS keeps automated backups (step 2) and can restore to any second in that window. A restore always creates a **new** instance:

```bash
aws rds restore-db-instance-to-point-in-time \
  --source-db-instance-identifier cargonex-prod \
  --target-db-instance-identifier cargonex-prod-restored \
  --restore-time 2026-11-24T09:30:00Z \
  --db-subnet-group-name cargonex-prod --vpc-security-group-ids sg-rds --no-publicly-accessible
aws rds wait db-instance-available --db-instance-identifier cargonex-prod-restored
```

Then point the `DATABASE_URL` parameter at the new endpoint, re-write `.env`, and run
`docker compose -f docker-compose.prod.yml up -d` to restart the backend. Once you are satisfied, rename or delete the old instance.

S3 files: turn on bucket versioning (`aws s3api put-bucket-versioning --bucket cargonex-$ENV-files --versioning-configuration Status=Enabled`)
to be able to restore deleted or overwritten files.

**demo** database: `docker compose exec db pg_dump -U cargonex cargonex > demo.sql` and
`docker compose exec -T db psql -U cargonex cargonex < demo.sql`. To reset the demo, drop the volume and run `seed-demo` again.

## Security checklist

- [ ] 443 open to office IPs / VPN only (prod); no port 22 anywhere
- [ ] `DOCS_ENABLED=false`, `APP_ENV=production`, unique 32+ character `JWT_SECRET`
- [ ] RDS not publicly accessible, encrypted, backups kept 7+ days
- [ ] S3 Block Public Access on, SSE-S3 on, no access keys on the server
- [ ] SES domain verified with SPF and DKIM
- [ ] Nginx headers present (step 7 curl) and `/api/v1/auth/login` rate-limited (5/min per IP)
