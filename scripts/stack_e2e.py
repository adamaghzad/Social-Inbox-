"""Run the end-to-end suite against the local Docker stack, then the document-service fail-closed scenario.

Usage: python scripts/stack_e2e.py [--no-build]

The suite runs inside a one-off worker-ingest container on the Compose network. It uses a new synthetic
organization and a disabled account: no messaging provider is contacted and nothing is sent. Fixture rows
stay in the development database because audit history is immutable.
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICE_URLS = ("RISK_SHADOW_URL", "SPAM_SHADOW_URL", "DOCUMENT_SERVICE_URL")


def disabled_services(environment):
    """Service URL variables that are empty in worker-ingest's rendered environment."""
    return [name for name in SERVICE_URLS if not environment.get(name)]


def compose(*args, check=True):
    print("+ docker compose " + " ".join(args), flush=True)
    return subprocess.run(["docker", "compose", *args], cwd=ROOT, check=check).returncode


def suite(marker, *environment):
    extra = [item for name in environment for item in ("-e", name)]
    return compose("run", "--rm", "--no-deps", "-e", "STACK_E2E=1", *extra, "worker-ingest",
                   "python", "-m", "pytest", "stack_tests", "-m", marker, "-p", "no:cacheprovider", check=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-build", action="store_true", help="reuse the current images")
    arguments = parser.parse_args()
    rendered = subprocess.run(["docker", "compose", "config", "--format", "json"], cwd=ROOT, check=True,
                              capture_output=True, text=True).stdout
    disabled = disabled_services(json.loads(rendered)["services"]["worker-ingest"].get("environment", {}))
    if disabled:
        print("Disabled by an empty value (probably in .env): " + ", ".join(disabled))
        print("Remove those lines to use the internal services; an empty value turns a service off.")
        return 2
    compose("up", "-d", *([] if arguments.no_build else ["--build"]))
    results = {"stack": suite("stack and not document_service_down")}
    compose("stop", "document-service")
    try:
        results["document service down (fail closed)"] = suite("document_service_down", "STACK_EXPECT_DOCUMENT_DOWN=1")
    finally:
        compose("start", "document-service")
    for name, code in results.items():
        print(f"{'PASS' if code == 0 else 'FAIL'}  {name}")
    return 0 if all(code == 0 for code in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
