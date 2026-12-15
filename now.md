# now

What is true today; rewritten every round.

## state

- 2026-12-15 (round 44, phase: compress): **unblocked Harbor with zero sudo** — installed rootless
  Docker under the user, so the public Terminal-Bench path is one adapter away.
  - **No `sudo usermod -aG docker`**: the alternative is **rootless Docker**. Installed
    `docker-rootless-extras` 29.10.2 (`rootlesskit`, `dockerd-rootless.sh`,
    `dockerd-rootless-setuptool.sh`) from `download.docker.com` plus the Arch
    `slirp4netns`/`libslirp`/`fuse-overlayfs` package payloads unpacked to `~/.local/bin` and
    `~/.local/lib` (no pacman write, no root), then `dockerd-rootless-setuptool.sh install --force`.
    `~/.config/systemd/user/docker.service` is **enabled and active**; socket
    `/run/user/1000/docker.sock`; userns via `/etc/subuid` (`mat 100000:65536`);
    `docker run --rm alpine:3.20 echo OK` → `OK`. `DOCKER_HOST=unix:///run/user/1000/docker.sock`
    is exported in `.bashrc` **above** the interactive guard and in `.bash_profile`, so
    non-interactive and login shells both see it.
  - **Harbor now sees the daemon.** `harbor environment list` + `docker` schema read fine; the
    ~35 Harbor environments remain untested end-to-end (a `harbor init` prompt aborted in a
    non-interactive shell).
  - **Still to write for `c10`:** one `PhiAgent(BaseAgent)` adapter (`name/version/setup/run`) and
    `harbor run -d terminal-bench/terminal-bench@5 -a <import_path> -m deepseek/deepseek-flash`
    — that is the public, non-saturated row.
  - **Docs:** `wiki/benchmarks/public-benchmarks.md` blocker section rewritten (rootless recipe),
    `learnings.md` 160/160 gained the rootless-Docker line.
  - **Proved:** `uv run python -m ci gates` **13/13 green**, `--prove` **13/13 rejected**,
    `uv run pytest` **58/58 passing**.

## next

1. Commit and push rounds 32–44 when mat approves.
2. Write `PhiAgent(BaseAgent)` and run one Terminal-Bench task via Harbor (the `c10` test).
3. R6-J stays the path for ground-truth-free work (frozen rubric, judge outside the arms).
