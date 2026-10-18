# LAN continuous integration

This repository uses its dedicated self-hosted runner on the private LAN server.
Jobs require `[self-hosted, linux, docker, backtest, lan]`. They do not fall back
to GitHub-hosted machines when the runner is offline; they remain queued.

The runner is an unprivileged Docker container with no host Docker socket and
no sudo. Python versions are installed by uv into the runner's private cache;
each job gets a fresh seeded virtual environment in RUNNER_TEMP. Keep application
pip installs inside that environment. The existing Python matrix is preserved.
Only pull requests originating in this repository are eligible for the LAN jobs.
Do not enable untrusted fork workflows on a persistent runner with LAN access.

Runner deployment and resource limits are maintained separately on the server.
The `docker` label describes the runner container, not a host Docker capability.
Artifact and cache storage can still incur GitHub charges independently of minutes.

Dockerfile builds use buildctl and a dedicated rootless BuildKit sidecar on the
runner private network. No host Docker socket is mounted and no image is pushed.
The build validates all Dockerfile stages and retains only the sidecar build cache.
