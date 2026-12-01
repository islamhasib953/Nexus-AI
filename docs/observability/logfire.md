# Logfire observability

Nexus-AI uses Pydantic Logfire as its OpenTelemetry-backed observability layer.
The API instruments FastAPI requests, SQLAlchemy queries, and outbound HTTP calls
used by model providers, embeddings, and Qdrant.

## Local development

The safe local defaults are:

```env
LOGFIRE_ENABLED=true
LOGFIRE_SEND_TO_LOGFIRE=false
LOGFIRE_TOKEN=
LOGFIRE_SERVICE_NAME=nexus-ai-api
LOGFIRE_SAMPLE_RATE=1.0
```

With these settings, spans are created locally but are not sent to Logfire Cloud.
No request headers, request bodies, response bodies, prompts, or document contents
are captured by the HTTP instrumentation.

To export telemetry to a Logfire project, set `LOGFIRE_SEND_TO_LOGFIRE=true` and
provide `LOGFIRE_TOKEN` through the local environment or a secret manager. Never
commit the token or paste it into source control. The official setup and project
token instructions are available at <https://logfire.pydantic.dev/docs/>.

## Production requirements

Production configuration fails fast when export is enabled without a token. Store
the token in the deployment secret store and inject it at runtime. Set a service
name per deployable component and use `LOGFIRE_SAMPLE_RATE` to control volume.

The application treats telemetry as non-critical: if Logfire cannot initialize,
the API logs the configuration failure and continues serving requests. This keeps
monitoring outages from becoming application outages, while still exposing the
failure to operators.

## Privacy and limitations

The current integration covers the Python API and its server-side dependencies.
The browser is correlated through the existing `X-Request-ID` response header;
browser-side Logfire export is intentionally not enabled because it would require
a separate public-client telemetry design and token policy.

Health endpoints are excluded from request tracing to avoid noisy telemetry.
SQL and HTTP spans remain correlated with the active request/run context through
OpenTelemetry context propagation.
