# Database backups

Daily PostgreSQL custom-format dumps (`pg_dump -Fc`) uploaded to a private S3 bucket with SSE-S3. Metadata is written to S3 **and** a Docker volume so history remains if PostgreSQL is down.

## Schedule

| Setting | Default |
| --- | --- |
| `BACKUP_SCHEDULE` | `0 2 * * *` (minute hour; daily only) |
| Timezone | `SHOP_TIMEZONE` (`Asia/Kolkata`) |
| Lock | `/var/lib/crm-backup/backup.lock` (flock, no overlap) |
| Catch-up | If no success in 23 hours, the scheduler runs once on start |

The backup container restarts independently of API/web (`restart: unless-stopped`).

## Object layout

```
s3://$S3_BACKUP_BUCKET/backups/crm_backup_YYYY-MM-DD_HH-MM-SS.dump
s3://$S3_BACKUP_BUCKET/metadata/runs/<uuid>.json
s3://$S3_BACKUP_BUCKET/metadata/index.json
```

Local mirror: Docker volume `madweb_crm_prod_backup_metadata`.

Lifecycle: 30 days (`infra/aws/s3-lifecycle.json`). Encryption: bucket default AES256 plus `ServerSideEncryption=AES256` on each upload. Upload is verified with `HeadObject` size.

Temporary dump files are deleted after a successful (or failed) run.

## Commands

From **Backups → Create and download backup**, an owner can save a fresh PostgreSQL
custom-format dump to their device. The API validates the archive with `pg_restore`
before serving it and records the request in the activity log. The file contains
customer, financial and account data. Store it on an encrypted device. The local
copy is independent of the scheduled S3 history and its retention policy.

```bash
./scripts/backup-now.sh
docker compose -f docker-compose.prod.yml --env-file .env.production logs -f backup
```

Host-only dump (no S3), still available:

```bash
./scripts/backup-postgres.sh
```

## Monitoring

| Place | Access |
| --- | --- |
| CRM **Backups** | Owner session at `/backups` |
| `/backup-status` | `BACKUP_STATUS_TOKEN`; noindex; rate-limited; access logged |
| S3 / volume JSON | Independent of the CRM database |

Statuses: `RUNNING`, `SUCCESS`, `FAILED`.

Public status never includes AWS keys, Postgres passwords, S3 pre-signed URLs, or customer records.

## IAM and bucket

See `DEPLOYMENT.md` and `infra/aws/backup-iam-policy.json`. Use the EC2 instance role. Enable Block Public Access and default encryption.

## What is not backed up here

The application does not keep uploaded images on the host. Restore recovers PostgreSQL (customers, bills, payments, jobs, users).
