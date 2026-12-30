"""Portable local checks. No remote targets. Use --full for the seven-day stress fixture."""

import argparse
import subprocess
import sys
import time

PY = sys.executable


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", action="store_true")
    args = parser.parse_args()
    commands = [
        [PY, "manage.py", "check"],
        [PY, "manage.py", "makemigrations", "--check", "--dry-run"],
        [PY, "manage.py", "test", "monitor", "--pattern=*_tests.py", "--noinput"],
        [PY, "-m", "pulse", "demo", "--headless"],
        [PY, "-m", "tools.v2_restore"],
        [PY, "-m", "tools.v2_journey"],
        [PY, "-m", "tools.v2_journey", "--width", "390"],
        [PY, "-m", "tools.v2_accessibility"],
    ]
    if args.full:
        commands.append([PY, "-m", "tools.v2_benchmark"])
    for command in commands:
        started = time.monotonic()
        subprocess.run(command, check=True)
        print(f"{' '.join(command[1:])} passed in {time.monotonic() - started:.1f}s", flush=True)


if __name__ == "__main__":
    main()
