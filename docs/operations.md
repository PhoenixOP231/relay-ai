# Operations

## Private Compose development

Install Docker Desktop with its WSL2 engine. Run these commands from the root after stopping any other process on port 8765. The initializer creates a private `.env` once. Existing files are never overwritten. If running with Docker only, generate the same three values in a secret manager and fill a copy of `.env.example`.

```powershell
uv run python checks/init_env.py
docker compose config --quiet
docker compose up -d --build --wait
curl.exe -fsS http://127.0.0.1:8765/healthz
docker compose exec app python manage.py createsuperuser
```

Compose starts PostgreSQL 18 in a named volume, applies migrations and binds only to loopback. `createsuperuser` is optional for ordinary local users and enables staff-only presets. Shut down with `docker compose down`. Keep the volume. The Compose database and native SQLite database are independent. The image runs as uid 10001. Keep the app filesystem read-only and give only the PDF worker and service temporary space in /tmp.

## Configuration

Direct Windows startup reads process environment variables. Compose loads `.env`. No dotenv file is implicitly sourced by Python.

| Variable | Scope |
|---|---|
| RELAY_ENV | development by default on native installs. Set production in hosted environments. Unknown values are rejected. |
| DJANGO_SECRET_KEY, VAULT_KEY | Random Django signing secret and Fernet key. Required in production. Development generates private files under .local when unset. Back up securely and separately. |
| ALLOWED_HOSTS | Comma-separated DNS names without schemes or ports. Explicit in production. First name is used by the container health probe. |
| ALLOW_REGISTRATION | 1 for self-registration. Production defaults to 0. Override the local Compose template before hosting. |
| TRUST_TLS_PROXY | Set 1 only behind an isolated trusted ingress that overwrites X-Forwarded-Proto. |
| HSTS_PRELOAD | Defaults to 0. Opt in only after validating the domain and subdomains. Production includes subdomains in HSTS. |
| SQLITE_PATH | Native development only. Defaults to .local/relay.sqlite3 with WAL. |
| PGHOST, PGDATABASE, PGUSER, PGPASSWORD, PGPORT | PGHOST enables PostgreSQL. Required for production. Port defaults to 5432. Compose supplies host, user and database. Use PGSSLMODE=verify-full and PGSSLROOTCERT for network databases. |
| MCP_HTTP_ENDPOINTS, MCP_STDIO_PRESETS | Deny by default. Comma-separated exact HTTPS URLs and JSON map of names to fixed command arrays. See [MCP configuration](mcp.md). |
| RELAY_OLLAMA_URL, RELAY_COMPATIBLE_URL | Operator model API bases ending in /v1. The first defaults to loopback port 11434. Compatible is disabled until set. |
| RELAY_EMBED_MODEL | Optional locally installed Ollama embedding model. Calls only 127.0.0.1 port 11434. Require local-only inference at the host. Otherwise retrieval uses word overlap. |
| RELAY_LIVE_PROVIDER, RELAY_LIVE_MODEL, RELAY_LIVE_KEY | Optional test environment only. See [providers](providers.md). |

## Hosted operation

1. Use CI to test and build the container. No registry publish or automatic release is configured. Promote a reviewed immutable image digest using your approved process. Pin vendor base images by digest before release.
2. Provision a private PostgreSQL database and separate migration and runtime roles. Grant runtime only required table and sequence access. The local Compose database owner is for development. Inject secrets from the host secret manager and configure TLS. Deny arbitrary network egress.
3. Apply `python manage.py migrate --noinput` once with the migration role before rolling out workers. Validate `python manage.py check --deploy`. Create an operator and authorized accounts with Django management commands. Keep registration closed.
4. Terminate HTTPS at a trusted reverse proxy, strip forwarded client headers, override X-Forwarded-Proto, preserve Host, disable buffering on /api/run and allow more than 180 seconds for streams. Restrict request size, concurrent connections and authentication attempts at ingress. The default container disables Uvicorn proxy header processing. Its IP quota will see the last proxy, so enforce individual limits at the edge. Limit the number of workers to the database connection budget of 15 per process.
5. Monitor /healthz, which checks the database, and structured run/audit events on stderr. Track failure rates, time to first text, latency, interrupted actions and billing. Run `python manage.py maintain` at least daily to purge expired notes, sessions and quotas and close abandoned runs. Do not log bodies, bearer tokens or query strings. Test each provider and MCP endpoint in staging under least privilege before exposure.

## Backup and recovery

- For native SQLite, use Python's SQLite backup API while running or stop the app and copy the complete database and WAL files. Save both key files securely outside the snapshot. Verify on a separate instance.
- For PostgreSQL, run `pg_dump -Fc -f relay.dump relay` with an authorized backup role. Encrypt the dump, restrict access and retain the matching vault key separately. Take a verified snapshot before migrations. Test `pg_restore --exit-on-error --no-owner -d relay_restore relay.dump` into an empty isolated database. Validate migrations, counts, ownership and decryption there with external delivery disabled.
- During recovery stop traffic, restore the last compatible application and database pair and reattach the corresponding vault key. If a signing secret was compromised, rotate it and invalidate sessions. Revoke and replace compromised provider keys. A new vault key alone cannot decrypt old credentials. Reconcile any running jobs with the external destination, run maintenance, then restore traffic. Never automatically replay a write after restore.
