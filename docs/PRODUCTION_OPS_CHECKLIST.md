# Production Ops Checklist — Secrets, MongoDB, TLS

This short checklist complements `docs/PRODUCTION_STRIPE_WEBHOOKS_AND_ROLLOUT.md` and lists concrete operational actions and recommendations for going live.

## Secrets

- Store all secrets in a managed secrets store (Vault, AWS Secrets Manager, GCP Secret Manager, or Docker Swarm / Kubernetes secrets). Do NOT commit secrets to the repository.
- Secrets to manage: `SECRET_KEY`, `MONGODB_URI`, `MONGO_ROOT_USER`, `MONGO_ROOT_PASSWORD`, `REDIS_URL`, `REDIS_PASSWORD`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `SENTRY_DSN`, `INTERNAL_API_TOKEN`.
- Ensure CI/CD injects secrets securely into the runtime environment and never prints them in logs.

## MongoDB (production topology)

- Use a managed MongoDB service (Atlas / DocumentDB) or self-host a replica set (3 nodes recommended) with authentication and TLS.
- Ensure `MONGODB_URI` points to the replica set connection string (mongodb+srv:// or mongodb:// with replica set params).
- Configure backup schedule and test restores regularly.
- Ensure `docker-compose.prod.yml` or k8s manifests do not run a single-node MongoDB in production unless behind a managed HA solution.
- Verify index creation at startup succeeds (app bootstrap logs index creation). If index creation fails, investigate permissions/roles.

## TLS & Proxy

- Terminate TLS at a trusted edge proxy / load balancer (ALB, nginx, Cloud Load Balancer). Ensure the proxy forwards the raw request body and preserves headers (especially `Stripe-Signature`).
- Configure HSTS and redirect HTTP→HTTPS at the edge.

## CORS

- Set `CORS_ORIGINS` to a comma-separated list of allowed front-end origins. The application will fail startup in production if `CORS_ORIGINS` is not set to explicit origins (no `*`).

## Operational runbook (quick actions)

1. Pre-deploy checklist: secrets available in secret manager; DB replica or managed DB, Redis configured with password, S3/MinIO credentials present, Sentry DSN set.
2. Deploy service (multiple replicas) and verify `/infrastructure/health` and `/services/health` endpoints.
3. Register Stripe webhook endpoint in Stripe dashboard, set `STRIPE_WEBHOOK_SECRET` from the dashboard into secrets manager.
4. Run smoke tests: use `scripts/stripe_webhook_harness.py` to post signed events to the webhook and verify invoice transitions.

## Emergency steps

- If signature verification causes issues, remove `STRIPE_WEBHOOK_SECRET` temporarily (emergency only) to allow permissive webhook parsing, then fix signature mismatch; do not leave permissive mode long.
- To stop live billing immediately: set `BILLING_ENABLED=false` in runtime configuration and redeploy.

## Where to find more detail

- Billing/developer guide: `docs/DEVELOPER_BILLING_GUIDE.md`
- Stripe webhooks & tests: `docs/STRIPE_WEBHOOKS.md` and `docs/PRODUCTION_STRIPE_WEBHOOKS_AND_ROLLOUT.md`
