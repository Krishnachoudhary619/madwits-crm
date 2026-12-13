# Madweb CRM — Production deployment

**Version:** 1.1  
**Purpose:** Deploy the accepted Docker stack to a single-shop host without changing business rules.

- **AWS EC2 + Nginx + S3 backups:** `DEPLOYMENT.md`, `BACKUP.md`, `RESTORE.md` at the repository root.
- **Temporary Render demo:** `docs/09-render-demo.md`. Do not point Render at Hetzner or `www.madwits.com`.

## Safety rules (all hosts)

- Never run `docker compose down -v` on production. That deletes the PostgreSQL volume.
- Never restore a dump onto a machine that still holds data you need, without an extra backup.
- Never commit `.env`, dumps, production data, or AWS keys.
- The API rejects placeholder `JWT_SECRET` and `POSTGRES_PASSWORD` values when `APP_ENV=production`.
- Test suites must not be run against the production database.
- Staff-management remains owner-only; attribution is not authorization.

## What the EC2 stack includes

- PostgreSQL 16 with named volume `madweb_crm_prod_postgres_data` (port **not** published)
- FastAPI runtime image (not published)
- Next.js standalone web image (not published)
- Nginx on host ports **80** and **443** only
- Backup scheduler writing encrypted objects to a private S3 bucket
- `APP_ENV=production` (Swagger/OpenAPI disabled)
- Alembic `upgrade head` on API start only (no table drop)

The CRM does not store uploaded customer files on disk today (bills/receipts are generated in the browser). Persistent shop data is PostgreSQL.

## One-command deploy (EC2)

```bash
cp .env.production.example .env.production   # first time only; do not overwrite a live file
# edit secrets, AWS_REGION, S3_BACKUP_BUCKET, BACKUP_STATUS_TOKEN, JWT_SECRET, POSTGRES_PASSWORD
chmod +x deploy.sh restore.sh scripts/backup-now.sh
./deploy.sh
```

## Health checks

- Through Nginx: `http://127.0.0.1/api/health`
- API (compose network): `docker compose -f docker-compose.prod.yml --env-file .env.production exec api curl -fsS http://127.0.0.1:8000/health`
- Database: `... exec api curl -fsS http://127.0.0.1:8000/health/ready`

## Owner UI

- Backup dashboard: `/backups`
- Private status page: `/backup-status` (token; not the CRM login)

## Rollback (application only)

Images are tagged `:prev` by `deploy.sh`. The Postgres volume is never touched.

```bash
docker tag madweb-crm-prod-api:prev madweb-crm-prod-api:latest
docker tag madweb-crm-prod-web:prev madweb-crm-prod-web:latest
docker compose -f docker-compose.prod.yml --env-file .env.production up -d api web nginx
```
