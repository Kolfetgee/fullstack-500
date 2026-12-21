"""Isolated local Docker Compose launcher. Never print interpolated configuration."""

import os
import secrets
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def configure(folder: Path) -> None:
    env = folder / ".env"
    if env.exists() or os.environ.get("POSTGRES_PASSWORD"):
        return
    with env.open("x", encoding="ascii", newline="\n") as f:
        f.write("POSTGRES_PASSWORD=" + secrets.token_hex(32) + "\n")
    env.chmod(0o600)


def main() -> None:
    configure(ROOT)
    command = ["docker", "compose", "-p", "fullstack500-demo", "-f", "docker-compose.yml"]
    subprocess.run([*command, "config", "--quiet"], cwd=ROOT, check=True)
    subprocess.run([*command, "up", "-d", "--build", "--wait"], cwd=ROOT, check=True)
    print("Demo ready. Default URL http://127.0.0.1:15173/")


if __name__ == "__main__":
    main()
