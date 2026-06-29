#!/bin/bash
set -e

# Payment Service — EC2 deployment script
# Usage: ./scripts/deploy.sh [--no-cache]
#   --no-cache   Rebuild images from scratch and recreate containers
#                (use after dependency changes in pyproject.toml)

NO_CACHE=0
for arg in "$@"; do
  case "$arg" in
    --no-cache|-f|--force)
      NO_CACHE=1
      ;;
    *)
      echo "Unknown argument: $arg"
      echo "Usage: ./scripts/deploy.sh [--no-cache]"
      exit 1
      ;;
  esac
done

echo "=== Payment Service Deploy ==="
if [ "$NO_CACHE" = "1" ]; then
  echo "Mode: clean rebuild (--no-cache)"
fi

# Detect docker compose command (v2 vs v1)
if docker compose version > /dev/null 2>&1; then
  DC="docker compose"
elif docker-compose --version > /dev/null 2>&1; then
  DC="docker-compose"
else
  echo "ERROR: Neither 'docker compose' nor 'docker-compose' found. Install Docker Compose."
  exit 1
fi
echo "Using: $DC"

# Check .env.production exists
if [ ! -f .env.production ]; then
  echo "ERROR: .env.production not found. Create it first."
  exit 1
fi

# Validate required env vars
set -a
source .env.production
set +a
if [ -z "$DATABASE_URL" ] || [ -z "$ENCRYPTION_KEY" ] || [ -z "$WEBHOOK_BASE_URL" ]; then
  echo "ERROR: DATABASE_URL, ENCRYPTION_KEY, and WEBHOOK_BASE_URL must be set in .env.production"
  exit 1
fi

echo "1. Building and starting services..."
if [ "$NO_CACHE" = "1" ]; then
  $DC -f docker-compose.prod.yml --env-file .env.production build --no-cache
  $DC -f docker-compose.prod.yml --env-file .env.production up -d --force-recreate
else
  $DC -f docker-compose.prod.yml --env-file .env.production up -d --build
fi

echo "2. Waiting for services to be healthy..."
sleep 8

echo "3. Running database migrations..."
$DC -f docker-compose.prod.yml --env-file .env.production exec -T api \
  python -c "
from alembic.config import Config
from alembic import command
cfg = Config('alembic.ini')
command.upgrade(cfg, 'head')
print('Migrations complete.')
"

echo "4. Checking health..."
for i in 1 2 3 4 5; do
  if curl -sf http://localhost:8001/health > /dev/null; then
    echo "   API healthy!"
    break
  fi
  echo "   Waiting... ($i/5)"
  sleep 3
done

echo ""
echo "=== Deploy complete ==="
echo ""
echo "API:      http://localhost:8001"
echo "Console:  http://localhost:8001/tools/payment-test"
echo "Docs:     http://localhost:8001/docs"
echo "Health:   http://localhost:8001/health/ready"
echo ""
echo "Services:"
$DC -f docker-compose.prod.yml --env-file .env.production ps
