# Phase 10 — Production Deployment and Final Verification

## Decision

**BLOCKED — AWS foundation exists, but application deployment is not yet verified.** The repository is prepared for an authorized deployment workflow. The EC2/ECR/SSM foundation was created, but GitHub Actions repository configuration and production identity/database/embedding settings are still missing. The application must not be described as live or production-ready from local evidence alone.

## Reviewed evidence

- Release gate: [Phase 9 verification](phase-9-release-verification.md)
- Remediation source of truth: [tracker](tracker.md)
- AWS deployment workflow: `.github/workflows/deploy.yml`
- Production compose: `docker-compose.production.yml`
- Production images: `apps/api/Dockerfile.production`, `apps/web/Dockerfile.production`
- Deployment command: `infra/aws/deploy-commands.sh`
- Smoke and rollback tooling: `scripts/production-smoke.ps1`, `scripts/rollback-production.sh`
- Production environment template: `.env.production.example`

## Intended deployment architecture

The existing implementation targets Docker containers on EC2, with ECR for immutable images and SSM for deployment. PostgreSQL/RDS is the production relational store. Qdrant is the vector store when configured, and Redis is an external scaling dependency if enabled. The intended identity boundary is OIDC/JWKS; secrets are expected to be injected through the deployment environment rather than committed. HTTPS, domain routing, backups, CloudWatch/alert delivery, and restore drills remain AWS-environment responsibilities.

The single-EC2 topology remains a documented availability limitation. The upgrade path is multiple instances behind a load balancer with managed database/vector/cache services and centralized telemetry.

## Local verification completed

- Backend tests, coverage gate, Ruff, mypy, and pip-audit pass locally.
- Frontend typecheck, lint, tests, build, and npm audit pass locally.
- Alembic upgrade and drift check pass locally.
- Production-auth configuration guards and tenant/approval/tool policies are covered by tests.
- No credentials were added to source or environment files.

## AWS resources created

- Region: `eu-central-1`.
- EC2: `i-02104a3dc8750624c`, `t3.micro`, IMDSv2 required, public IP `3.121.236.120`, instance role `nexus-ai-ec2-ssm-role`.
- ECR: immutable repositories `nexus-ai-api` and `nexus-ai-web`.
- GitHub OIDC provider: `token.actions.githubusercontent.com`.
- GitHub deploy role: `nexus-ai-github-deploy-role`, restricted to `islamhasib953/Nexus-AI` on `main`, with repository-scoped ECR push and EC2-scoped SSM deployment permissions.
- SSM visibility was verified for the instance through the Run Command target selector.

## Blocked production checks

The following were not silently treated as passed:

- Building/scanning/running the production containers: Docker unavailable.
- GitHub Actions deployment: GitHub is not authenticated in the available browser session, so repository variables/secrets could not be configured or a workflow run verified.
- AWS ECR/EC2/SSM application deployment: the EC2 foundation exists, but no production `.env.production` was installed because the identity issuer/JWKS, database, embedding provider, and approved credentials are not available.
- PostgreSQL/RDS migration and backup/restore drill: production database unavailable.
- OIDC/JWKS live authentication and key rotation: issuer unavailable.
- Qdrant/Redis connectivity and persistence: services unavailable.
- Real model, MCP, CRM/finance/support integrations: approved credentials and endpoints unavailable.
- Network-path SSE, HTTPS/CORS/domain smoke tests, CloudWatch alerts, and browser E2E: target environment unavailable.

## Required operator actions before deployment

1. Configure the already-created AWS EC2/ECR/SSM foundation with TLS/domain routing, restricted ingress, and backups; then configure the GitHub repository variables and deploy-role secret.
2. Provision RDS PostgreSQL and the approved Qdrant/cache services, then run migrations against a backup-protected staging database first.
3. Configure the production OIDC issuer/JWKS and inject secrets through AWS Secrets Manager or the approved equivalent. Do not paste secrets into chat or commit them.
4. Configure approved model, embedding, MCP, and business integrations and run the production smoke suite using non-destructive test data.
5. Run the rollback and restore drills, capture the deployed immutable commit/image tag, and review the smoke results before changing the decision to READY.

## Final release status

**READY locally as a release candidate; BLOCKED for production.** The exact repository commit at review was `05593fb4b68c5e6da593a0160566d91c7dc1c873`, with uncommitted remediation changes in the working tree. No deployed commit exists.
