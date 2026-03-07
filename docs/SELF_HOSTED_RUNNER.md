# Self-hosted GitHub Actions Runner

This document describes how to provision, register, and maintain a self-hosted GitHub Actions runner suitable for running the `true_e2e` workflow and other network-sensitive CI tasks.

Why use a self-hosted runner

- Provides direct network access to private VPC resources and IP-whitelisted services.
- Reduces flakiness caused by public-hosted networking and NAT issues.
- Allows you to control instance sizing, installed tooling, and security posture.

When to use

- `true_e2e` and other tests that require access to internal services, databases, or whitelisted third-party APIs.

Prerequisites

- A VM (recommended Ubuntu 22.04 LTS) in the same VPC or network with access to the services under test.
- Docker installed (if tests use docker-compose/test containers).
- A GitHub repository admin or Org owner to create runner registration tokens.

Recommended instance sizing

- Small to medium (2 vCPU, 4-8 GB RAM) is fine for the small `true_e2e` suite. Scale up if you run heavy workloads or parallel jobs.

Provisioning steps (example)

1. Create a VM in your cloud provider inside the same network used by the services under test.

2. SSH into the VM and install prerequisites (example for Ubuntu):

```bash
sudo apt update && sudo apt install -y curl jq git docker.io docker-compose
sudo usermod -aG docker $USER
```

3. Obtain a registration token for the repository (or organization):

- Repo level: Settings → Actions → Runners → New self-hosted runner → Follow steps and copy the token (valid for a short time).
- Alternatively, create a temporary token via the GitHub REST API if automating.

4. Register and install the runner

- This repo includes `scripts/install-runner.sh` which automates registration and service installation. Usage on the VM:

```bash
sudo ./scripts/install-runner.sh <REG_TOKEN> <OWNER> <REPO>
# Example:
sudo ./scripts/install-runner.sh ghf_xxx my-org britdocai
```

Notes on `install-runner.sh`

- The script downloads a specific runner release and runs `./config.sh` with `--unattended` and registers a system service via `svc.sh`.
- It creates an `actions` user and installs the runner under `/home/actions/actions-runner` by default.

Runner labels and naming

- Give the runner descriptive labels (example: `self-hosted`, `true-e2e`, `linux`, `vpc`) so workflows can target it with `runs-on: [self-hosted, true-e2e]`.

Security recommendations

- Run the runner inside a dedicated account/project with least-privilege networking.
- Firewall: restrict inbound SSH and allow only required outbound access.
- Use GitHub `Environments` for secret scoping; only workflows targeting the `true-e2e` environment should receive production-like secrets.
- Rotate registration tokens when decommissioning the runner.

Maintenance & updates

- Keep the runner binary and system packages patched. Re-run `./config.sh` with a new token to re-register if needed.
- To update the runner binary, stop the service, replace runner files, and restart the service. The GitHub Actions runner release notes are available on GitHub.

Troubleshooting

- Check runner logs: `/home/actions/actions-runner/_diag` and systemd (`sudo journalctl -u actions.runner.* -f` depending on service wrapper).
- Common issues:
  - Token expired: re-generate and reconfigure with `./config.sh --token <new>`.
  - Missing Docker permission: ensure `actions` user is in the `docker` group or use `sudo` in job steps.

Ephemeral alternatives

- If you prefer not to maintain a long-running VM, you can provision a temporary VM at workflow start, register a runner, run tests, then deregister and destroy the VM. This is more complex but reduces attack surface.

Auditability

- Use repository settings and runner UI to monitor runner activity. Keep an inventory of runner hostnames, labels, and owners.

Example `true-e2e` runner selection in workflow

```yaml
jobs:
  true-e2e:
    runs-on: [self-hosted, true-e2e]
```

Further reading

- GitHub docs: Self-hosted runners (https://docs.github.com/en/actions/hosting-your-own-runners)
