# Database restore

Dumps are PostgreSQL custom format (`-Fc`). `pg_restore` is used, never a SQL replay that drops unrelated clusters.

## Restore into a new empty database (safe test)

Does not modify `POSTGRES_DB`:

```bash
FRESH=1 TARGET_DB=madweb_crm_restore ./restore.sh backups/crm_backup_YYYY-MM-DD_HH-MM-SS.dump
```

Confirm with:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production exec postgres \
  psql -U "$POSTGRES_USER" -d madweb_crm_restore -c '\dt'
```

Drop the test database when finished (`DROP DATABASE madweb_crm_restore`) — never drop `POSTGRES_DB` by accident.

## Restore over the running production database

1. Take a fresh backup first: `./scripts/backup-now.sh`
2. Run:

```bash
./restore.sh backups/crm_backup_YYYY-MM-DD_HH-MM-SS.dump
```

3. Type the production database name to confirm.
4. Restart API if connections dropped:  
   `docker compose -f docker-compose.prod.yml --env-file .env.production restart api`

## List dumps

```bash
docker compose -f docker-compose.prod.yml --env-file .env.production exec backup \
  python3 -c "import os,boto3; c=boto3.client('s3',region_name=os.environ['AWS_REGION']);
print('\\n'.join(o['Key'] for o in c.list_objects_v2(Bucket=os.environ['S3_BACKUP_BUCKET'], Prefix='backups/').get('Contents') or []))"
```

## New EC2 instance (disaster recovery)

1. Launch Ubuntu, install Docker, attach an IAM role that can read the backup bucket.
2. Clone this repo. Copy `.env.production` from a secure store (passwords, `JWT_SECRET`, bucket name). Do **not** reuse a stolen `.env` from git; it should never have been committed.
3. `./deploy.sh` — creates an empty Postgres volume and starts the stack.
4. `./restore.sh backups/crm_backup_....dump` and confirm the database name.
5. Place TLS files in `certs/` if you use HTTPS, then `./deploy.sh` again (or `docker compose ... up -d nginx`).
6. Sign in as owner. Staff passwords are in the restored database.

The old EC2 volume is not required if S3 dumps and `.env.production` exist.

## Validation the script performs

- Downloads from S3
- Rejects empty files
- Checks the `PGDMP` custom-format header
- Requires typing the database name before overwrite
