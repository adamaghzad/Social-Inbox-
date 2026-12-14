"""One-shot bootstrap/migration entry point; never imported by the API or workers."""
import os
import subprocess
import sys
import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url

MIGRATOR = "inbox_migrator"
RUNTIME = "inbox_runtime"
IMMUTABLE = {"audit_logs", "category_versions", "approvals"}


def prepare_roles(connection, migrator, runtime, migration_password, runtime_password, schema="public"):
    if migrator == runtime or min(len(migration_password), len(runtime_password)) < 24:
        raise ValueError("Distinct roles and database passwords of at least 24 characters are required")
    with connection.transaction():
        for role, password in ((migrator, migration_password), (runtime, runtime_password)):
            if not connection.execute("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,)).fetchone():
                connection.execute(sql.SQL("CREATE ROLE {} LOGIN").format(sql.Identifier(role)))
            connection.execute(sql.SQL("ALTER ROLE {} WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                                       "NOINHERIT NOREPLICATION NOBYPASSRLS PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
            # NOINHERIT alone does not prevent SET ROLE through an existing membership.
            parents = connection.execute("SELECT parent.rolname FROM pg_auth_members m "
                                         "JOIN pg_roles parent ON parent.oid=m.roleid "
                                         "JOIN pg_roles child ON child.oid=m.member WHERE child.rolname=%s", (role,)).fetchall()
            for (parent,) in parents:
                connection.execute(sql.SQL("REVOKE {} FROM {}").format(sql.Identifier(parent), sql.Identifier(role)))
        database = connection.execute("SELECT current_database()").fetchone()[0]
        # PUBLIC grants otherwise allow runtime-created temporary shadow tables.
        connection.execute(sql.SQL("REVOKE CREATE, TEMPORARY ON DATABASE {} FROM PUBLIC").format(sql.Identifier(database)))
        connection.execute(sql.SQL("GRANT CONNECT, TEMPORARY ON DATABASE {} TO {}").format(sql.Identifier(database), sql.Identifier(migrator)))
        connection.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(sql.Identifier(database), sql.Identifier(runtime)))
        connection.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(database), sql.Identifier(runtime)))
        connection.execute(sql.SQL("REVOKE CREATE ON SCHEMA {} FROM PUBLIC").format(sql.Identifier(schema)))
        connection.execute(sql.SQL("REVOKE ALL ON SCHEMA {} FROM {}").format(sql.Identifier(schema), sql.Identifier(runtime)))
        connection.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(migrator)))
        connection.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(runtime)))
        # Adopt existing installations too. Extension-owned objects remain owned by bootstrap.
        objects = connection.execute("SELECT c.relname,c.relkind FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                                     "WHERE n.nspname=%s AND c.relkind IN ('r','p','S') "
                                     "AND NOT EXISTS (SELECT 1 FROM pg_depend d WHERE d.classid='pg_class'::regclass "
                                     "AND d.objid=c.oid AND d.deptype='e') ORDER BY c.relkind,c.relname", (schema,)).fetchall()
        # Table ownership also transfers its owned sequences; process tables first.
        for name, kind in sorted(objects, key=lambda row: row[1] == "S"):
            connection.execute(sql.SQL("ALTER {} {} OWNER TO {}").format(
                sql.SQL("SEQUENCE" if kind == "S" else "TABLE"), sql.Identifier(schema, name), sql.Identifier(migrator)))
        if connection.execute("SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                              "WHERE n.nspname=%s AND p.proname='reject_immutable_change' AND p.pronargs=0", (schema,)).fetchone():
            connection.execute(sql.SQL("ALTER FUNCTION {}() OWNER TO {}").format(
                sql.Identifier(schema, "reject_immutable_change"), sql.Identifier(migrator)))


def grant_runtime(connection, migrator=MIGRATOR, runtime=RUNTIME, schema="public"):
    with connection.transaction():
        connection.execute(sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA {} FROM {}, PUBLIC").format(sql.Identifier(schema), sql.Identifier(runtime)))
        connection.execute(sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA {} FROM {}, PUBLIC").format(sql.Identifier(schema), sql.Identifier(runtime)))
        tables = connection.execute("SELECT tablename FROM pg_tables WHERE schemaname=%s", (schema,)).fetchall()
        for (table,) in tables:
            privileges = "SELECT" if table == "alembic_version" else "SELECT, INSERT" if table in IMMUTABLE else "SELECT, INSERT, UPDATE, DELETE"
            connection.execute(sql.SQL("GRANT {} ON {} TO {}").format(sql.SQL(privileges), sql.Identifier(schema, table), sql.Identifier(runtime)))
        connection.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(sql.Identifier(schema), sql.Identifier(runtime)))
        # New tables fail closed for mutations until post-migration grants are applied.
        for target in (runtime, "PUBLIC"):
            role = sql.SQL("PUBLIC") if target == "PUBLIC" else sql.Identifier(target)
            connection.execute(sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} REVOKE ALL ON TABLES FROM {}").format(
                sql.Identifier(migrator), sql.Identifier(schema), role))
        connection.execute(sql.SQL("ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA {} GRANT SELECT, INSERT ON TABLES TO {}").format(
            sql.Identifier(migrator), sql.Identifier(schema), sql.Identifier(runtime)))


def main():
    bootstrap = make_url(os.environ["DATABASE_URL"])
    if bootstrap.get_backend_name() != "postgresql":
        raise ValueError("Managed database provisioning requires PostgreSQL")
    migration_password = os.environ["POSTGRES_MIGRATION_PASSWORD"]
    runtime_password = os.environ["POSTGRES_RUNTIME_PASSWORD"]
    with psycopg.connect(bootstrap.set(drivername="postgresql").render_as_string(hide_password=False)) as connection:
        connection.execute("CREATE EXTENSION IF NOT EXISTS vector")
        connection.commit()
        prepare_roles(connection, MIGRATOR, RUNTIME, migration_password, runtime_password)
    migration_url = bootstrap.set(username=MIGRATOR, password=migration_password)
    environment = {key: value for key, value in os.environ.items() if not key.startswith("POSTGRES_")}
    environment["DATABASE_URL"] = migration_url.render_as_string(hide_password=False)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, env=environment)
    with psycopg.connect(migration_url.set(drivername="postgresql").render_as_string(hide_password=False)) as connection:
        grant_runtime(connection)
    print("Migrations complete; API/workers use a non-owner, non-superuser database role.")


if __name__ == "__main__":
    main()
