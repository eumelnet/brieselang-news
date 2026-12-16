# Brieselang News

Self-hosted local news radar for Brieselang, Bredow and Zeestow.

Pilot: **https://brieselang-news.e.mcsps.de** · Kubernetes namespace `brieselang-news`.

## Implemented

- Django website, search/category filters, individual source links, RSS `/feed.xml`.
- 13 sources: municipal news, events, closures, police and fire bulletins, Café Naschkatze, Landkreis Havelland and six RSS feeds.
- Scheduled collection, robots.txt checks, source health at `/quellen/`, database advisory lock.
- Per-item change detection, immutable extracted text revisions, idempotent imports.
- Private tip form with CSRF, honeypot and session-based throttling; Django editorial UI at `/redaktion/`.
- PostgreSQL with persistent storage and daily validated dumps (14 days retention).
- Tests and container build in GitHub Actions; images tagged with full Git commit SHA.

The pilot publishes **headlines and source links**, preserving extracted source text internally for comparison. Dates without a year remain as stated by the source. Initial imports retain original publication dates.

`collect_news` checks all enabled sources. The collector CronJob runs `collect_news --due` every 15 minutes (traffic and police/fire every run, sports every six hours, others hourly). Regional RSS and county teasers require a local place name; Unser Havelland requires it in the headline. The local club feed is included in full. Zero local results are normal. Only approved HTTPS hosts are fetched, including redirects. Article links must stay on the source host. The blocklist in `news/collect.py` also applies to embedded RSS references.

## Development

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py collect_news
DEBUG=true .venv/bin/python manage.py runserver
.venv/bin/python manage.py test
```

SQLite is used only for local development. Production selects PostgreSQL via `DB_HOST`.

## Gewerbe A–Z (`/gewerbe/`)

`migrate` installs an editorial starter list based on Google Maps research (December 2026). Edit these entries under `/redaktion/` → Gewerbeeinträge. Maps links open a search; the scheduled job uses OpenStreetMap, not Google Places. This is a directory, not a complete trade register.

Run `.venv/bin/python manage.py collect_businesses` after migration. In Kubernetes, after deploying the new image and migrations, start the first sync or refresh on demand:

```sh
kubectl -n brieselang-news create job --from=cronjob/businesses businesses-$(date +%s)
```

The CronJob runs Mondays at 04:43 Europe/Berlin. It queries named places within the municipal boundary via Overpass, maps tags to German categories in `news/management/commands/collect_businesses.py` and replaces missing OSM records. Failed, empty or sharply reduced (>20% loss) imports retain the previous data. OSM records are keyed by object ID. Hide duplicates via **Sichtbar**; deleting them allows reimport. For local corrections, hide the imported record and add an editorial entry. Check editorial listings separately for closures and address changes.

## Container build

Push to `main` runs tests and publishes `ghcr.io/eumelnet/brieselang-news:<full-sha>` and `:main`. No local Docker is needed. The GHCR package must be publicly pullable or an imagePullSecret must be configured. Builds do not have cluster credentials.

## Deployment

Prerequisites: ingress class `nginx`, ClusterIssuer `letsencrypt`, StorageClass `local-path`, DNS pointing to ingress.

Create namespace and a `news-secrets` Secret containing `SECRET_KEY`, `POSTGRES_DB=news`, `POSTGRES_USER=news`, `POSTGRES_PASSWORD`. Generate random values; do not commit them. Keep a secure external recovery copy.

Set `k8s/kustomization.yaml`'s image tag to the built full commit SHA, then:

```sh
kubectl apply -k k8s
kubectl -n brieselang-news rollout status deployment/web
kubectl -n brieselang-news create job --from=cronjob/collector collector-initial
kubectl -n brieselang-news logs job/collector-initial
kubectl -n brieselang-news exec -it deployment/web -- python manage.py createsuperuser
```

Editorial credentials are created interactively, not included in images or manifests. Add/disable sources in the editorial UI; each new source format needs a matching adapter and an allowed hostname in `news/collect.py`.

For the initial pilot an editorial superuser `redaktion` has been provisioned. Its generated password is stored in the namespace's `news-editor` Secret. Retrieve it locally with:

```sh
kubectl -n brieselang-news get secret news-editor -o jsonpath='{.data.password}' | base64 -d
```

Log in at `/redaktion/`. After changing the password in Django, update or remove the bootstrap Secret accordingly.

## Operation and recovery

```sh
kubectl -n brieselang-news get pods,cronjobs,jobs,ingress,certificate
kubectl -n brieselang-news logs deployment/web --since=30m
kubectl -n brieselang-news create job --from=cronjob/database-backup backup-manual
```

Source health is public at `/quellen/`; HTTP readiness at `/healthz` verifies the database. Collector errors fail the Job and remain visible per source. A missing source item does not imply cancellation or reopening. Closures and municipal bulletins use publication date plus same-day ordinal; reordering can require editorial correction. Identical headlines with the same publication date are skipped across sources; different wording is not merged.

Backups are custom-format `pg_dump` files on the `backups` PVC. Restore into an empty database with `pg_restore -U news -d news <file>`. Verify restore separately before replacing data. Local-path database and backup volumes share the node failure domain; copy dumps to your existing off-node backup system for disaster recovery. No HA is implied by this single-node pilot.

Before opening as a regular public service, fill in the operator's actual imprint/contact details and retention policy. The pilot currently identifies itself as such and links to this project for contact.

## Initial deployment verification (2026-10-24)

- GitHub Actions run `40064664774`: tests and image build successful.
- Deployed image: `ghcr.io/eumelnet/brieselang-news:c2ad3a2b3ecaee0a40b86fbdda07a9efbd9ef66c`.
- Valid Let's Encrypt certificate; external HTTPS pages, stylesheet, RSS and CSRF-protected tip submission checked.
- 46 source items imported (20 municipal news, 20 events, 5 closures, 1 opening).
- Second in-cluster collection: zero new items and zero changes.
- Database dump restored into a separate temporary database: all 46 stories present; temporary database removed afterwards.
- Temporary test submission removed after successful verification.
