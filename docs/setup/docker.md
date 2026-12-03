# Running Neo ERP with Docker

You need Docker Desktop (Windows, macOS) or Docker Engine with the Compose plugin (Linux).

## Everything in one container

```bash
cp .env.example .env          # optional: add ANTHROPIC_API_KEY, or leave it empty for mock mode
docker compose up --build
```

This starts:

| Service | What it does | Address |
| --- | --- | --- |
| `db` | PostgreSQL with the `neo_erp` and `neo_erp_test` databases | localhost:5432 (user `neo`, password `neo`) |
| `migrate` | Applies migrations and loads sample data, then exits | |
| `command` | The Command Centre, serving every product | http://localhost:8000 (API docs at `/docs`) |
| `worker` | Delivers events between products | |

## One container per product

Add a profile to start a product in its own container as well:

```bash
docker compose --profile procurement up --build    # Procurement on http://localhost:8103
docker compose --profile products up --build       # every product, each in its own container
```

| Product | Image | Port |
| --- | --- | --- |
| Command Centre (all products) | `neo-erp-command` | 8000 |
| Sales | `neo-erp-sales` | 8102 |
| Procurement | `neo-erp-procurement` | 8103 |

`GET /health` on any container lists the products it serves, and `GET /platform/products` lists every product and whether it is available yet.

Build a single image without Compose:

```bash
docker build -f docker/Dockerfile --target procurement -t neo-erp-procurement .
```

## Tests inside Docker

```bash
docker compose up -d --build
docker compose exec command python -m pytest
```

## Resetting the database

```bash
docker compose down --volumes     # deletes all data
docker compose up --build
```

## Troubleshooting

- **Port 5432 is already in use.** Another PostgreSQL is running on your machine. Stop it, or change the left-hand port of `db` in `docker-compose.yml` (for example `"5433:5432"`).
- **`migrate` exited with an error.** Run `docker compose logs migrate` to see which migration failed.
