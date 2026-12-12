"""Exercise actual runtime permissions, not SQL-string mocks."""
import os
import secrets
import uuid
import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import sessionmaker
from app.migrate import prepare_roles, grant_runtime
from app.models import Message
from app.services.workflow import approve_draft, request_send
from app.services.delivery import deliver
from .test_postgres import pg_factory, initialize, principal

pytestmark = pytest.mark.postgres


def test_runtime_role_can_deliver_but_cannot_own_or_mutate_history(pg_factory):
    org, user, member, account, mid, did = initialize(pg_factory)
    with pg_factory() as db:
        schema = db.scalar(text("SELECT current_schema()"))
    with pg_factory.begin() as db:
        db.execute(text("CREATE TABLE alembic_version (version_num varchar(32))"))
    assert schema.startswith("test_")
    suffix = uuid.uuid4().hex
    migrator, runtime = "migration_" + suffix, "runtime_" + suffix
    migration_password, runtime_password = secrets.token_hex(24), secrets.token_hex(24)
    url = make_url(os.environ["TEST_POSTGRES_URL"])
    admin_url = url.set(drivername="postgresql").render_as_string(hide_password=False)
    runtime_engine = migration_engine = None
    try:
        with psycopg.connect(admin_url) as connection:
            prepare_roles(connection, migrator, runtime, migration_password, runtime_password, schema)
            grant_runtime(connection, migrator, runtime, schema)
            # Repeat provisioning with existing tables/data: no destructive reset.
            prepare_roles(connection, migrator, runtime, migration_password, runtime_password, schema)
            grant_runtime(connection, migrator, runtime, schema)
        runtime_engine = create_engine(url.set(username=runtime, password=runtime_password), connect_args={"options": f"-csearch_path={schema},public"})
        factory = sessionmaker(runtime_engine, expire_on_commit=False)
        with factory.begin() as db:
            assert db.execute(text("SELECT rolsuper,rolcreatedb,rolcreaterole,rolreplication,rolbypassrls FROM pg_roles WHERE rolname=current_user")).one() == (False,)*5
            p = principal(db, user, member)
            approve_draft(db, p, did, 1)
            identity = request_send(db, p, did, 1).id
        calls = []
        class Provider:
            def send(self, *args, **kwargs):
                calls.append(args)
                return "observed-fixture-send"
        deliver(identity, factory, lambda _: Provider())
        with factory() as db:
            assert db.get(Message, mid).status == "sent"
        assert len(calls) == 1
        for command in (
            "UPDATE audit_logs SET action='tampered'",
            "DELETE FROM approvals",
            "UPDATE category_versions SET version=999",
            "TRUNCATE audit_logs",
            "ALTER TABLE audit_logs DISABLE TRIGGER ALL",
            "CREATE TABLE prohibited (id integer)",
            "CREATE TEMPORARY TABLE audit_logs (id integer)",
            "SET ROLE " + migrator,
            "DELETE FROM alembic_version",
        ):
            with pytest.raises(ProgrammingError) as denied:
                with runtime_engine.begin() as connection:
                    connection.execute(text(command))
            assert denied.value.orig.sqlstate == "42501", command
        migration_engine = create_engine(url.set(username=migrator, password=migration_password), connect_args={"options": f"-csearch_path={schema},public"})
        with migration_engine.begin() as connection:
            connection.execute(text("CREATE TABLE future_immutable (id integer)"))
        with runtime_engine.begin() as connection:
            connection.execute(text("INSERT INTO future_immutable VALUES (1)"))
            assert connection.execute(text("SELECT * FROM future_immutable")).scalar() == 1
        with pytest.raises(ProgrammingError):
            with runtime_engine.begin() as connection:
                connection.execute(text("DELETE FROM future_immutable"))
    finally:
        if runtime_engine: runtime_engine.dispose()
        if migration_engine: migration_engine.dispose()
        # Only remove grants/objects in this test's disposable schema and generated roles.
        with psycopg.connect(admin_url) as connection:
            from psycopg import sql
            connection.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
            connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
            for role in (runtime, migrator):
                connection.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM {}").format(sql.Identifier(connection.info.dbname), sql.Identifier(role)))
                connection.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
