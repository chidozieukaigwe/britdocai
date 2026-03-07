## VM Deployment (Docker Compose)

This section shows a simple, production-friendly way to deploy the built Docker image to a single VM (DigitalOcean Droplet, EC2 instance, etc.) using `docker-compose`. The CI pipeline will build and push an image tagged by commit SHA (for example `ghcr.io/<org>/britdocai:<sha>`). The VM will pull that image and run containers from it.

Key ideas

- CI pushes an image to a registry.
- The VM pulls the image and restarts the service (via `docker-compose` or `docker run`).
- Use environment variable substitution so the `docker-compose` file references the image provided by the CI job (`IMAGE` environment variable).

Example `docker-compose.prod.yml`

```yaml
version: '3.8'
services:
	britdocai:
		image: "${IMAGE}"
		restart: unless-stopped
		environment:
			- ENV=production
			- MONGODB_URI=${MONGODB_URI}
			- REDIS_URL=${REDIS_URL}
			- STRIPE_SECRET_KEY=${STRIPE_SECRET_KEY}
		ports:
			- "80:80"
		logging:
			driver: json-file
			options:
				max-size: "10m"
				max-file: "3"
```

Notes:

- The `image` field uses `${IMAGE}` which will be supplied by the CI deploy step (exported as an environment variable on the remote host before running `docker-compose`).
- Keep secrets out of this file. Use an `.env` file or export values from a secrets manager into the VM environment (see below).

Example `.env` (store on the VM, not in source control)

```env
MONGODB_URI=mongodb+srv://user:pass@cluster0.xxxxx.mongodb.net/ocr_prod
REDIS_URL=redis://:password@redis-host:6379/0
STRIPE_SECRET_KEY=sk_live_xxx
# IMAGE will be set by the deploy script from CI
# IMAGE=ghcr.io/org/britdocai:abcdef1234
```

Example remote deploy script (what CI runs over SSH)

```bash
# run on the remote VM (example commands executed by CI via SSH)
set -euo pipefail

# IMAGE variable comes from CI: e.g. ghcr.io/org/britdocai:<sha>
export IMAGE="ghcr.io/my-org/britdocai:${COMMIT_SHA}"

# ensure .env exists and docker-compose file is present
cd /srv/britdocai || exit 1

# update image and restart with zero-downtime if possible
docker-compose pull || true
docker-compose up -d

# quick health check (adjust path as appropriate)
sleep 5
curl -fsS --max-time 10 http://localhost/health || {
	echo "Health check failed" 1>&2
	exit 1
}

echo "Deploy finished: ${IMAGE}"
```

How CI injects `IMAGE` during SSH deploy

- The CI job exports `IMAGE=ghcr.io/<org>/britdocai:<sha>` and the SSH action runs commands that use that var. The SSH action example in the workflow uses `export IMAGE=...` before invoking `docker-compose` so the compose substitution picks it up.

Security and operational recommendations

- Store secrets on the VM in a protected `.env` with filesystem permissions limited to the deploy user (e.g., `chmod 600 /srv/britdocai/.env`).
- Use a least-privilege DB user and scoped storage credentials.
- Use SSH key authentication for CI (store the private key in GitHub Secrets) and restrict SSH access by IP where possible.
- Keep the VM patched and monitor disk, CPU, and logs.
- Keep the previous image tags available in the registry so a rollback is as simple as changing `IMAGE` to the previous tag.

Rollback strategy

- Manual rollback: set `IMAGE` to a previous image tag and run the same `docker-compose pull && docker-compose up -d` steps.
- Automated rollback: in CI, run a post-deploy health check and, on failure, SSH to the host and reset `IMAGE` to the previous tag or run `docker-compose rollback` if you use an orchestrator that supports it.

Advanced notes

- For graceful zero-downtime deploys consider using a reverse proxy on the VM (nginx) and a short connection draining window during `docker-compose` restarts.
- For multiple VMs behind a load balancer, perform rolling deploys one host at a time.
