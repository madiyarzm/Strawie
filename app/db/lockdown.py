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
    t record;
    r text;
BEGIN
    FOR t IN
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p')
          AND NOT c.relrowsecurity
          AND pg_has_role(current_user, c.relowner, 'MEMBER')
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.relname);
    END LOOP;

    FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', r);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', r);
        END IF;
    END LOOP;
END
$$;
"""


def lock_down_public_schema(conn: Connection) -> None:
    """Enable RLS on every public table and revoke the Supabase API roles. Postgres only."""
    if conn.dialect.name != "postgresql":
        return
    conn.execute(text(_LOCKDOWN_SQL))
