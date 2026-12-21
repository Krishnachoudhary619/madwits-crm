# Production deployment (AWS EC2)

Single-shop CRM: Next.js, FastAPI, PostgreSQL, Nginx, S3 backups. No Kubernetes.

Target: Ubuntu on EC2. Images are multi-arch (`amd64` and `arm64` / Graviton).

## 1. AWS EC2

1. Launch Ubuntu 24.04 LTS (x86_64 or arm64).
2. Size: 2 vCPU / 4 GB RAM is enough for 5–20 users.
3. Storage: 40 GB gp3 or larger; Postgres lives in a Docker volume on this disk.
4. Security group inbound:
   - 22 from your IP
   - 80 and 443 from the internet (or the shop network)
   - **Do not** open 5432, 8000, or 3000
5. Attach an IAM instance profile (section 3). Do not put AWS access keys on the instance.
6. Point the DNS A record (for example `crm.clientdomain.com`) at the instance public IP.

## 2. Docker on the instance

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu
# log out and back in
docker compose version
```

Clone this repository to `/opt/madwits-crm` (or similar) as a user in the `docker` group.

## 3. IAM role

Create an instance role with the policy in `infra/aws/backup-iam-policy.json` (replace the bucket name). Attach it to the EC2 instance.

Required actions:

- `s3:ListBucket`, `s3:GetBucketLocation` on the bucket ARN
- `s3:PutObject`, `s3:GetObject`, `s3:AbortMultipartUpload` on `bucket/*`

The backup job and the API both use the instance metadata credentials. No `AWS_ACCESS_KEY_ID` in `.env.production`.

## 4. S3 bucket

```bash
aws s3api create-bucket --bucket YOUR_BUCKET --region ap-south-1 \
  --create-bucket-configuration LocationConstraint=ap-south-1
aws s3api put-public-access-block --bucket YOUR_BUCKET --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
aws s3api put-bucket-encryption --bucket YOUR_BUCKET --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'
aws s3api put-bucket-lifecycle-configuration --bucket YOUR_BUCKET \
  --lifecycle-configuration file://infra/aws/s3-lifecycle.json
```

Keep Block Public Access on. Lifecycle expires `backups/` and `metadata/` after 30 days (`BACKUP_RETENTION_DAYS`).

## 5. Environment file

```bash
cp .env.production.example .env.production
```

Set unique non-placeholder values for `POSTGRES_PASSWORD`, `JWT_SECRET` (32+ characters), `S3_BACKUP_BUCKET`, `AWS_REGION`, `BACKUP_STATUS_TOKEN` (32+ characters), `PUBLIC_URL`, and `COOKIE_SECURE=true` when serving HTTPS. Optionally set `SENTRY_AUTH_TOKEN` so production web builds upload source maps.

Never commit `.env.production`. Never overwrite a live env file during later deploys.

## 6. TLS certificates

For HTTPS, copy Let's Encrypt (or other) files to `certs/fullchain.pem` and `certs/privkey.pem`. Nginx enables 443 when both exist. First boot can stay HTTP on port 80.

## 7. First deploy

```bash
chmod +x deploy.sh restore.sh scripts/backup-now.sh
./deploy.sh
```

The script:

1. Checks Docker / Compose
2. Checks required env vars
3. Builds images (tags previous `:latest` as `:prev`)
4. Starts Postgres and waits until it accepts connections
5. Starts API (`alembic upgrade head` only)
6. Starts web, Nginx, backup scheduler
7. Checks health
8. Checks S3 from the backup container

It never deletes volumes and never runs database resets. Re-running it is the subsequent-deploy path (`git pull` then `./deploy.sh`).

Create the first owner after the stack is up:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production exec api \
  python -m app.cli create-admin --username owner --display-name "Shop Owner" --password 'choose-a-strong-password'
```

## 8. URLs

| URL | Who |
| --- | --- |
| `$PUBLIC_URL` | Shop users (CRM login) |
| `$PUBLIC_URL/backups` | Owner, CRM session |
| `$PUBLIC_URL/backup-status` | Operator with `BACKUP_STATUS_TOKEN` |

## 9. Rollback

Database volume is not rolled back (restore a dump if you must). Application images:

```bash
docker tag madweb-crm-prod-api:prev madweb-crm-prod-api:latest
docker tag madweb-crm-prod-web:prev madweb-crm-prod-web:latest
docker tag madweb-crm-prod-nginx:prev madweb-crm-prod-nginx:latest
docker compose -f docker-compose.prod.yml --env-file .env.production up -d api web nginx
```

## 10. Architecture

```
Internet → :80/:443 Nginx
              ├─ /backup-status → api:8000
              └─ / → web:3000 → api:8000 (server-side)
         postgres:5432 (internal only)
         backup scheduler → postgres dump → S3
         backup_metadata volume (JSON) shared api ← backup
```

Uploads: this CRM does not persist shop-floor document files on the server. Object storage is used for **database dumps**, not for bill PDFs (those are generated in the browser).

## 11. Troubleshooting

- `deploy.sh` fails S3 check: instance role, region, or bucket name. Database was not wiped; fix IAM and re-run.
- Nginx 502: `docker compose ... logs web api`
- Login cookie missing: `COOKIE_SECURE=true` requires HTTPS.
- ARM instance: Docker pulls `postgres:16` and `nginx` multi-arch automatically.
