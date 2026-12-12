"""Exercise real local PostgreSQL/MinIO restoration without starting restored workers."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
TABLES = ("organizations", "users", "memberships", "categories", "category_versions", "messages", "attachments", "drafts", "approvals", "outbox")


def compose(*arguments, **options):
    return subprocess.run(["docker", "compose", "exec", "-T", *arguments], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options)


def sql(database, statement, check=True):
    return compose("postgres", "psql", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-U", "inbox", "-d", database, "-c", statement, check=check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-demo", action="store_true", required=True, help="Acknowledge local demonstration data and disabled provider accounts")
    parser.parse_args()
    compose("api", "python", "-c", "from app.recovery_storage import check_local_environment; check_local_environment()", check=True)
    database = "inbox_restore_"+uuid.uuid4().hex
    if not re.fullmatch(r"inbox_restore_[0-9a-f]{32}", database):
        raise RuntimeError("Invalid isolated restore target")
    local = ROOT/".local"
    local.mkdir(exist_ok=True)
    created = False
    report = {}
    try:
        with tempfile.TemporaryDirectory(prefix="restore-", dir=local) as directory:
            dump = Path(directory)/"database.dump"
            before = {table: int(sql("inbox", "SELECT count(*) FROM "+table).stdout) for table in TABLES}
            with dump.open("wb") as stream:
                result = subprocess.run(["docker", "compose", "exec", "-T", "postgres", "pg_dump", "-U", "inbox", "-d", "inbox", "--format=custom", "--no-owner", "--no-privileges"],
                                        cwd=ROOT, stdout=stream, stderr=subprocess.PIPE)
                result.check_returncode()
            compose("postgres", "createdb", "-U", "inbox", "-T", "template0", database, check=True)
            created = True
            with dump.open("rb") as stream:
                compose("postgres", "pg_restore", "--exit-on-error", "--no-owner", "--no-privileges", "-U", "inbox", "-d", database, stdin=stream, check=True)
            after = {table: int(sql(database, "SELECT count(*) FROM "+table).stdout) for table in TABLES}
            if before != after:
                raise RuntimeError("Restored row counts differ; keep the local fixture quiet while exercising the drill")
            version = sql(database, "SELECT version_num FROM alembic_version").stdout.decode().strip()
            # Test actual immutable trigger behavior inside the isolated restored database.
            org = sql(database, "SELECT id FROM organizations LIMIT 1").stdout.decode().strip()
            if not re.fullmatch(r"[0-9a-f-]{36}", org):
                raise RuntimeError("An explicitly seeded local organization is required")
            sql(database, "INSERT INTO audit_logs (id,org_id,action,resource_id,details,created_at) VALUES ('restore-fixture','"+org+"','fixture','fixture','{}',now())")
            attempt = sql(database, "UPDATE audit_logs SET action='tamper' WHERE id='restore-fixture'", check=False)
            if attempt.returncode == 0 or b"immutable record" not in attempt.stderr:
                raise RuntimeError("Restored append-only trigger did not reject mutation")
            report.update(database_restore=True, migration_version=version, preserved_tables=len(TABLES), immutable_trigger=True, restored_workers_started=False)
            storage = compose("api", "python", "-m", "app.recovery_storage", check=True)
            report["storage"] = json.loads(storage.stdout)
    finally:
        if created:
            # Target was generated/validated above and is never the source database.
            compose("postgres", "dropdb", "--force", "-U", "inbox", database, check=True)
    report["temporary_database_cleaned"] = True
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        # Do not print environment values, SQL data, connection URLs or dump contents.
        raise SystemExit("Restore drill command failed (exit "+str(exc.returncode)+"); no success is claimed.") from None
