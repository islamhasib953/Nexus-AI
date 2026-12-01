#!/usr/bin/env bash
set -euo pipefail
cd /opt/nexus-ai
export NEXUS_API_IMAGE="${NEXUS_API_IMAGE:?missing API image}"
export NEXUS_WEB_IMAGE="${NEXUS_WEB_IMAGE:?missing web image}"
export DEPLOY_SHA="${DEPLOY_SHA:?missing deployed commit}"
export REPOSITORY_URL="${REPOSITORY_URL:?missing repository URL}"
export AWS_REGION="${AWS_REGION:-eu-central-1}"

ECR_REGISTRY="${NEXUS_API_IMAGE%%/*}"
aws ecr get-login-password --region "$AWS_REGION" |
  docker login --username AWS --password-stdin "$ECR_REGISTRY"

if [[ ! -d .git ]]; then
  rm -rf /opt/nexus-ai
  git clone --filter=blob:none --no-checkout "$REPOSITORY_URL" /opt/nexus-ai
  cd /opt/nexus-ai
fi
git fetch --depth 1 origin "$DEPLOY_SHA"
git checkout --force "$DEPLOY_SHA"
test -f .env.production
test -f docker-compose.production.yml

docker compose -f docker-compose.production.yml --env-file .env.production pull
docker compose -f docker-compose.production.yml --env-file .env.production run --rm api uv run alembic upgrade head
docker compose -f docker-compose.production.yml --env-file .env.production up -d --remove-orphans
curl --fail --retry 10 http://127.0.0.1:8000/api/v1/health/ready
curl --fail --retry 10 http://127.0.0.1/
