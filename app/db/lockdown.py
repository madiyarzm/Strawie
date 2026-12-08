"""Keep Supabase's public API out of our tables.

The database lives on Supabase, which exposes the `public` schema through
PostgREST and GraphQL to its `anon` and `authenticated` roles. Strawie never
uses those APIs: the backend connects directly as the table owner. So every
table gets row level security with no policies (the API roles see nothing; the
owner bypasses RLS) and the API roles lose all privileges, now and for tables
created later.

Idempotent. Runs in migration 012 and again on every startup, so tables added
by later migrations are covered without anyone remembering to.
"""

from sqlalchemy import text
from sqlalchemy.engine import Connection

_LOCKDOWN_SQL = """
DO $$
DECLARE
    obj record;
    api_roles text[];
    r text;
BEGIN
    -- Never queue behind a busy table during a deploy: fail fast, retry next boot.
    PERFORM set_config('lock_timeout', '5s', true);

    SELECT coalesce(array_agg(rolname), '{}') INTO api_roles
    FROM pg_roles WHERE rolname IN ('anon', 'authenticated');

    -- Only objects this role owns (with inherited privileges): the owner
    -- bypasses RLS, so the app keeps full access. Anything else is left alone,
    -- so one foreign-owned table can't make the whole step fail.
    FOR obj IN
        SELECT c.relname, c.relkind, c.relrowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p', 'v', 'm', 'f', 'S')
          AND pg_has_role(current_user, c.relowner, 'USAGE')
    LOOP
        IF obj.relkind IN ('r', 'p') AND NOT obj.relrowsecurity THEN
            EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', obj.relname);
        END IF;
        FOREACH r IN ARRAY api_roles LOOP
            IF obj.relkind = 'S' THEN
                EXECUTE format('REVOKE ALL ON SEQUENCE public.%I FROM %I', obj.relname, r);
            ELSE
                EXECUTE format('REVOKE ALL ON TABLE public.%I FROM %I', obj.relname, r);
            END IF;
        END LOOP;
    END LOOP;

    -- Tables and sequences this role creates later start without API access.
    FOREACH r IN ARRAY api_roles LOOP
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
        EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', r);
    END LOOP;
END
$$;
"""


def lock_down_public_schema(conn: Connection) -> None:
    """Enable RLS on every public table and revoke the Supabase API roles. Postgres only."""
    if conn.dialect.name != "postgresql":
        return
    conn.execute(text(_LOCKDOWN_SQL))
