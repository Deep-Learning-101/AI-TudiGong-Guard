# Codespace lab: Hermes x Tudigong, unattended

`.devcontainer/hermes-lab/devcontainer.json` makes a Codespace from this
repo self-installing: on start, `on-start.sh` launches `setup.sh` in the
background, which installs Hermes (official install.sh) and this package,
writes the Hermes config (NVIDIA provider from the `NVIDIA_API_KEY`
Codespaces secret, a Nemotron model picked from the live NIM catalog,
and the `lab` MCP server wired through `tudigong.proxy` in enforce
mode), runs a no-LLM proxy self-check (`rpc_check.py`), tries a Hermes
one-shot comparison when the CLI supports it, and commits a results
summary to `results/`.

User-facing play instructions (Traditional Chinese): `PLAY.md`.
Manual, step-by-step variant of the same wiring: `../codespace/SETUP.md`.
