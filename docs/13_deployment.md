# 25–27. Deployment guide (local, Docker, Render, Railway), operations

Supported runtime: **Python 3.13**, **PostgreSQL 14+** (tested on 16). SQLite is not supported (the code uses
PostgreSQL row locks, partial unique indexes and triggers).

## 1. Local development — Windows (PowerShell)

Step-by-step instructions, tested from a clean unzip: **[RUN_ON_WINDOWS.md](../RUN_ON_WINDOWS.md)**
(Docker Desktop or Python + PostgreSQL). Short version of the Python route:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\setup_local.py      # asks for the PostgreSQL 'postgres' password
.\.venv\Scripts\python.exe manage.py runserver
```

`scripts/setup_local.py` writes `.env` with random keys, creates the database, migrates, seeds reference data and
fictional demo accounts (`demo_credentials.txt`) and runs the demo scenario. Calling `.venv\Scripts\python.exe`
directly avoids PowerShell's *"running scripts is disabled"* error. If you prefer activating the venv, allow scripts
for your user once: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, then `.\.venv\Scripts\Activate.ps1`.

Urdu translations are committed pre-compiled, so GNU gettext is only needed if you change `django.po`
(`python manage.py compilemessages -l ur`).

To run the tests: `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`, then `.\.venv\Scripts\python.exe -m pytest`.

## 2. Local development — Linux / macOS

```bash
sudo apt install python3.13 python3.13-venv postgresql      # Debian/Ubuntu; use brew on macOS
python3.13 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
sudo -u postgres psql -c "ALTER USER postgres PASSWORD 'choose-a-password';"   # if it has none
python scripts/setup_local.py
python manage.py runserver
```

`demo_credentials.txt` is created with permissions 0600 and is git-ignored. Passwords are random on every run.

## 3. Docker Compose (PostgreSQL + web)

```bash
python scripts/setup_local.py --docker      # writes .env with random keys and a database password
docker compose up --build                   # http://localhost:8000
docker compose exec web python manage.py seed_demo_accounts
docker compose exec -e EMAIL_BACKEND=django.core.mail.backends.locmem.EmailBackend web python manage.py run_demo_scenario
```

Compose runs production settings over plain HTTP on localhost (`SECURE_SSL_REDIRECT=false`, no HSTS) and keeps
documents in a private Docker volume (`ALLOW_LOCAL_PRIVATE_STORAGE=true`). Never expose that configuration publicly;
real deployments use private S3-compatible storage (§4). Tested 2026-12-08: build, start, sign-in with MFA, PDF
download.

## 4. Render (Blueprint)

1. Push the repository to GitHub (private).
2. Render dashboard → **New → Blueprint** → select the repository. `render.yaml` creates: a PostgreSQL database,
   the Docker web service (health check `/health/`), a daily cron (`run_scheduled_jobs`, 05:00 PKT), and an
   environment group with generated secrets.
3. Fill the `sync: false` variables:
   * `FIELD_ENCRYPTION_KEY` — generate locally (command above). **Store a copy offline**: losing it makes encrypted CNICs unreadable.
   * `STORAGE_BUCKET`, `STORAGE_ENDPOINT`, `STORAGE_ACCESS_KEY`, `STORAGE_SECRET_KEY` — a *private* bucket (AWS S3, Cloudflare R2, Backblaze B2, Wasabi). Render disks are ephemeral; production refuses to start without storage.
   * `ALLOWED_HOSTS` (`pakrent-verify.onrender.com`), `CSRF_TRUSTED_ORIGINS` (`https://pakrent-verify.onrender.com`), `SITE_URL` (used in QR codes).
   * E-mail SMTP settings.
4. Deploy. The container entrypoint runs `migrate`; `collectstatic` runs at image build (translations are pre-compiled).
5. Create the first system administrator from the Render **Shell**:
   `python manage.py create_system_admin --email admin@your-domain --name "Administrator"` (prompts for password).
6. For a public demo keep `DEMO_MODE=true` and run `seed_demo_accounts` in the Shell. For real use set
   `DEMO_MODE=false`, configure an SMS gateway, and replace demonstration jurisdictions with verified data.

## 5. Railway

1. **New Project → Deploy from GitHub repo**; Railway detects the `Dockerfile`.
2. **Add → Database → PostgreSQL**. In the web service's Variables add `DATABASE_URL=${{Postgres.DATABASE_URL}}`.
3. Add every variable from `.env.example` (generate keys as above), plus `DJANGO_SETTINGS_MODULE=config.settings.production`,
   storage credentials, `ALLOWED_HOSTS=<app>.up.railway.app`, `CSRF_TRUSTED_ORIGINS=https://<app>.up.railway.app`, `SITE_URL`.
4. Settings → Networking → **Generate Domain**. Health check path: `/health/`.
5. Scheduled jobs: create a second service from the same repo with **Cron Schedule** `0 0 * * *` and start command
   `python manage.py run_scheduled_jobs`, sharing the same variables.
6. First admin: `railway run python manage.py create_system_admin --email ... --name ...` (Railway CLI) or the service shell.

## 6. Custom domain and HTTPS

* Render: Settings → Custom Domains → add `verify.example.pk`; create the CNAME (or ALIAS/A for apex) it shows. Render issues a Let's Encrypt certificate automatically.
* Railway: Settings → Networking → Custom Domain → CNAME to the given target; certificate is automatic.
* Then update `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (`https://verify.example.pk`) and `SITE_URL`. **QR codes embed `SITE_URL`**: set it before generating real documents.
* Production settings force HTTPS redirect, secure cookies and HSTS (1 year). Only enable HSTS preload after confirming every subdomain serves HTTPS.
* Self-hosted: put Nginx/Caddy in front of gunicorn, terminate TLS, and pass `X-Forwarded-Proto` (trusted via `SECURE_PROXY_SSL_HEADER`).

## 7. Migrations and static files

```bash
python manage.py migrate --plan          # preview
python manage.py migrate                 # apply (runs automatically at container start)
python manage.py makemigrations --check  # CI: fails if models and migrations differ
python manage.py collectstatic --noinput # at image build; WhiteNoise serves hashed, compressed files
```

Deploy schema changes in two steps when removing columns (deploy code that no longer uses the column, then the
migration that drops it). Always take a backup before migrating production.

## 8. Backup and restore

```bash
# Backup: database (pg_dump custom format) + local private media + SHA-256 manifest
DATABASE_URL=postgres://... PRIVATE_MEDIA_ROOT=./private_media scripts/backup.sh /secure/backups

# Restore into a NEW, empty database (verifies the manifest first)
TARGET_DATABASE_URL=postgres://.../pakrent_restore TARGET_MEDIA_ROOT=./restored_media \
  scripts/restore.sh /secure/backups/pakrent-20261207T010000Z
python manage.py shell -c "from apps.audit.services import verify_chain; print(verify_chain())"
```

* With S3 storage, enable bucket **versioning** and lifecycle rules (or cross-region replication) instead of the media tar.
* Managed PostgreSQL (Render/Railway) also has provider snapshots; keep the `pg_dump` copies as an independent backup.
* Keep `FIELD_ENCRYPTION_KEY`, `HASH_PEPPER` and `AUDIT_CHECKPOINT_KEY` in a separate secure store: a database backup is useless without them.
* Test a restore at least monthly. `tests/test_backup_restore.py` runs backup → restore → chain verification automatically.
* Windows: run the scripts from Git Bash or WSL, or use `pg_dump -Fc` / `pg_restore` directly.

## 9. Monitoring

| What | How |
|---|---|
| Liveness | `GET /health/` (checks DB); platform health check + external uptime monitor |
| Logs | Gunicorn access log and Django logs to stdout; each response carries an `X-Request-ID` (accepted from the proxy or generated) that is also stored in audit entries |
| Security | `/admin-panel/security/` (failed logins, lockouts, denials, OTP failures) |
| Integrity | `/admin-panel/audit/` → *Verify chain*. The daily job writes an HMAC-signed checkpoint (`audit_auditcheckpoint`); export it off-site |
| Jobs | Cron service logs of `run_scheduled_jobs` (reminders sent, agreements activated/expired) |
| Errors | Add Sentry (`sentry-sdk`) with `send_default_pii=False` if desired |
| Capacity | Platform CPU/memory metrics; see PERFORMANCE.md for measured baselines |

## 10. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `ImproperlyConfigured: Production requires private object storage` | Set `STORAGE_*` or (not recommended) `ALLOW_LOCAL_PRIVATE_STORAGE=true` |
| `SMS_PROVIDER=console writes one-time codes to the logs` at startup | `DEMO_MODE=false` needs a real SMS provider or `SMS_PROVIDER=disabled` (e-mail OTP) |
| `DisallowedHost` / 400 Bad Request | Add the host to `ALLOWED_HOSTS` |
| CSRF failure page after login | `CSRF_TRUSTED_ORIGINS` must include the scheme: `https://host` |
| Redirect loop behind a proxy | Proxy must send `X-Forwarded-Proto: https` |
| Static files 404 / 500 with DEBUG off | Run `collectstatic`; the Docker build does this |
| Urdu UI shows English | Check `locale/ur/LC_MESSAGES/django.mo` exists; after editing `django.po` run `compilemessages -l ur` (needs gettext) |
| `InvalidToken` when viewing identities | Wrong `FIELD_ENCRYPTION_KEY` for this database |
| OTP never arrives (demo) | Console provider prints to server log; demo accounts also see the code on screen |
| `psycopg.OperationalError` | Check `DATABASE_URL`, that PostgreSQL is running and accepts the user |
| PowerShell "running scripts is disabled" | See §1: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` or call `.venv\Scripts\python.exe` directly |
| 429 Too Many Requests in API tests | Raise `API_RATE_USER` / `API_RATE_ANON` in a test environment only |
