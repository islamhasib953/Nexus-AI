# Project documentation

Start here:

- [Running Nexus-AI locally (Docker and non-Docker)](RUNNING.md)
- [Project status: what is verified and what is not](PROJECT_STATUS.md)
- [Configuration reference](operations/configuration-reference.md) and [local development guide](operations/local-development-guide.md)

Design records:

- [System design](architecture/phase-1-system-design.md), [data model](architecture/phase-1-data-model.md) and the [Mermaid diagrams](architecture/README.md)
- [API contract](api/phase-1-api-contract.md) and [OpenAPI](api/openapi-v1.yaml)
- [Security architecture](security/phase-1-security-architecture.md), [permission matrix](security/phase-0-permission-matrix.md) and [Round 4 hardening](security/round4-hardening.md)
- [Model gateway](architecture/phase-5-model-gateway.md), [smart router](architecture/phase-6-smart-router.md), [agent guide](architecture/phase-7-agent-development-guide.md)
- [Architecture decisions](decisions/)
- [Operations runbooks](operations/) and [Qdrant notes](qdrant.md)
- [Role scenarios](scenarios/) used by the end-to-end tests

Company knowledge base (seeded into the chat): `apps/api/seed_data/knowledge/` (PDF, DOCX and Markdown, listed in `manifest.yaml`).
