"""Platform admin portal tables, SECURITY DEFINER functions, tenant devices, and password setup tokens.

Revision ID: 040_platform_portal
Revises: 039_policy_effective_dates
Create Date: 2026-12-31
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "040_platform_portal"
down_revision = "039_policy_effective_dates"
branch_labels = None
depends_on = None


_FUNCTIONS_SQL = """
CREATE OR REPLACE FUNCTION platform_require_session(p_token_hash text)
RETURNS TABLE(admin_id uuid, admin_name text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT a.id, a.full_name
    FROM platform_sessions s
    JOIN platform_admins a ON a.id = s.admin_id
    WHERE s.token_hash = p_token_hash
      AND s.expires_at > now()
      AND a.is_active = true
    LIMIT 1;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'PLATFORM_SIGNED_OUT';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION platform_find_admin(p_email text)
RETURNS TABLE(id uuid, email text, full_name text, password_hash text, is_active boolean)
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    SELECT a.id, a.email, a.full_name, a.password_hash, a.is_active
    FROM platform_admins a
    WHERE lower(a.email) = lower(trim(p_email))
      AND a.is_active = true
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION platform_create_session(
    p_admin_id uuid,
    p_token_hash text,
    p_expires_at timestamptz
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    INSERT INTO platform_sessions (id, admin_id, token_hash, expires_at, created_at)
    VALUES (gen_random_uuid(), p_admin_id, p_token_hash, p_expires_at, now());
END;
$$;

CREATE OR REPLACE FUNCTION platform_delete_session(p_token_hash text)
RETURNS void
LANGUAGE sql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
    DELETE FROM platform_sessions WHERE token_hash = p_token_hash;
$$;

CREATE OR REPLACE FUNCTION platform_me(p_token_hash text)
RETURNS TABLE(id uuid, email text, full_name text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    RETURN QUERY
    SELECT a.id, a.email, a.full_name
    FROM platform_sessions s
    JOIN platform_admins a ON a.id = s.admin_id
    WHERE s.token_hash = p_token_hash
      AND s.expires_at > now()
      AND a.is_active = true
    LIMIT 1;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'PLATFORM_SIGNED_OUT';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION platform_list_tenants(
    p_token_hash text,
    p_search text DEFAULT NULL,
    p_status text DEFAULT NULL,
    p_tenant_id uuid DEFAULT NULL,
    p_limit integer DEFAULT 50,
    p_offset integer DEFAULT 0
)
RETURNS TABLE(
    id uuid,
    name text,
    subdomain text,
    display_name text,
    logo_url text,
    is_active boolean,
    is_suspended boolean,
    suspended_reason text,
    suspended_at timestamptz,
    android_face_terminal_enabled boolean,
    created_at timestamptz,
    owner_name text,
    owner_email text,
    total bigint
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_search text := NULLIF(lower(trim(COALESCE(p_search, ''))), '');
    v_status text := NULLIF(upper(trim(COALESCE(p_status, ''))), '');
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    RETURN QUERY
    WITH enriched AS (
        SELECT
            t.id,
            t.name::text AS name,
            t.subdomain::text AS subdomain,
            t.display_name::text AS display_name,
            t.logo_url::text AS logo_url,
            t.is_active,
            t.is_suspended,
            t.suspended_reason,
            t.suspended_at,
            t.android_face_terminal_enabled,
            t.created_at,
            owner.full_name::text AS owner_name,
            owner.email::text AS owner_email
        FROM tenants t
        LEFT JOIN LATERAL (
            SELECT u.full_name, u.email
            FROM users u
            JOIN user_roles ur ON ur.user_id = u.id AND ur.tenant_id = u.tenant_id
            JOIN roles r ON r.id = ur.role_id AND r.tenant_id = ur.tenant_id
            WHERE u.tenant_id = t.id
              AND r.code = 'TENANT_ADMIN'
            ORDER BY u.created_at ASC
            LIMIT 1
        ) owner ON true
        WHERE (p_tenant_id IS NULL OR t.id = p_tenant_id)
          AND (
              v_status IS NULL
              OR (v_status = 'SUSPENDED' AND t.is_suspended = true)
              OR (v_status = 'ACTIVE' AND t.is_suspended = false AND t.is_active = true)
              OR (v_status = 'INACTIVE' AND t.is_active = false)
          )
          AND (
              v_search IS NULL
              OR lower(t.name) LIKE '%' || v_search || '%'
              OR lower(t.subdomain) LIKE '%' || v_search || '%'
              OR lower(t.display_name) LIKE '%' || v_search || '%'
              OR lower(COALESCE(owner.email, '')) LIKE '%' || v_search || '%'
          )
    )
    SELECT
        e.id,
        e.name,
        e.subdomain,
        e.display_name,
        e.logo_url,
        e.is_active,
        e.is_suspended,
        e.suspended_reason,
        e.suspended_at,
        e.android_face_terminal_enabled,
        e.created_at,
        e.owner_name,
        e.owner_email,
        COUNT(*) OVER () AS total
    FROM enriched e
    ORDER BY e.created_at DESC
    LIMIT LEAST(GREATEST(p_limit, 1), 100)
    OFFSET GREATEST(p_offset, 0);
END;
$$;

CREATE OR REPLACE FUNCTION platform_tenant_setup(
    p_token_hash text,
    p_tenant_id uuid
)
RETURNS TABLE(
    branches bigint,
    departments bigint,
    designations bigint,
    users bigint,
    employees bigint,
    devices bigint,
    shift_templates bigint,
    policies bigint
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    PERFORM 1 FROM platform_require_session(p_token_hash);

    IF NOT EXISTS (SELECT 1 FROM tenants t WHERE t.id = p_tenant_id) THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    RETURN QUERY
    SELECT
        (SELECT COUNT(*) FROM branches b WHERE b.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM departments d WHERE d.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM designations g WHERE g.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM users u WHERE u.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM employees e WHERE e.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM tenant_devices td WHERE td.tenant_id = p_tenant_id AND td.is_active = true)::bigint,
        (SELECT COUNT(*) FROM shift_templates st WHERE st.tenant_id = p_tenant_id)::bigint,
        (SELECT COUNT(*) FROM policy_master pm WHERE pm.tenant_id = p_tenant_id AND pm.deleted_at IS NULL)::bigint;
END;
$$;

CREATE OR REPLACE FUNCTION platform_update_tenant(
    p_token_hash text,
    p_tenant_id uuid,
    p_display_name text DEFAULT NULL,
    p_logo_url text DEFAULT NULL,
    p_android_face_terminal_enabled boolean DEFAULT NULL,
    p_note text DEFAULT NULL
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    UPDATE tenants t
    SET
        display_name = COALESCE(NULLIF(trim(p_display_name), ''), t.display_name),
        logo_url = CASE WHEN p_logo_url IS NOT NULL THEN NULLIF(trim(p_logo_url), '') ELSE t.logo_url END,
        android_face_terminal_enabled = COALESCE(p_android_face_terminal_enabled, t.android_face_terminal_enabled)
    WHERE t.id = p_tenant_id
    RETURNING t.name INTO v_tenant_name;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        'TENANT_UPDATED',
        p_tenant_id,
        v_tenant_name,
        NULLIF(trim(COALESCE(p_note, '')), ''),
        now()
    );
END;
$$;

CREATE OR REPLACE FUNCTION platform_set_suspended(
    p_token_hash text,
    p_tenant_id uuid,
    p_suspend boolean,
    p_reason text DEFAULT NULL
)
RETURNS TABLE(user_id uuid)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
    v_was_suspended boolean;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name, t.is_suspended INTO v_tenant_name, v_was_suspended
    FROM tenants t
    WHERE t.id = p_tenant_id
    FOR UPDATE;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    IF v_was_suspended = p_suspend THEN
        RAISE EXCEPTION 'PLATFORM_NO_CHANGE';
    END IF;

    IF p_suspend THEN
        UPDATE tenants
        SET is_suspended = true,
            suspended_reason = NULLIF(trim(COALESCE(p_reason, '')), ''),
            suspended_at = now()
        WHERE id = p_tenant_id;
    ELSE
        UPDATE tenants
        SET is_suspended = false,
            suspended_reason = NULL,
            suspended_at = NULL
        WHERE id = p_tenant_id;
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        CASE WHEN p_suspend THEN 'TENANT_SUSPENDED' ELSE 'TENANT_RESUMED' END,
        p_tenant_id,
        v_tenant_name,
        NULLIF(trim(COALESCE(p_reason, '')), ''),
        now()
    );

    IF p_suspend THEN
        RETURN QUERY
        UPDATE users u
        SET token_version = u.token_version + 1
        WHERE u.tenant_id = p_tenant_id
        RETURNING u.id;
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION platform_record_added(
    p_token_hash text,
    p_tenant_id uuid
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name INTO v_tenant_name
    FROM tenants t
    WHERE t.id = p_tenant_id;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (v_admin_id, v_admin_name, 'TENANT_ADDED', p_tenant_id, v_tenant_name, NULL, now());
END;
$$;

CREATE OR REPLACE FUNCTION platform_record_invite_sent(
    p_token_hash text,
    p_tenant_id uuid,
    p_note text DEFAULT NULL
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name INTO v_tenant_name
    FROM tenants t
    WHERE t.id = p_tenant_id;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        'INVITE_SENT',
        p_tenant_id,
        v_tenant_name,
        NULLIF(trim(COALESCE(p_note, '')), ''),
        now()
    );
END;
$$;

CREATE OR REPLACE FUNCTION platform_list_branches(
    p_token_hash text,
    p_tenant_id uuid
)
RETURNS TABLE(id uuid, name text, code text)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    PERFORM 1 FROM platform_require_session(p_token_hash);

    IF NOT EXISTS (SELECT 1 FROM tenants t WHERE t.id = p_tenant_id) THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    RETURN QUERY
    SELECT b.id, b.name::text, b.code::text
    FROM branches b
    WHERE b.tenant_id = p_tenant_id
      AND b.is_active = true
    ORDER BY b.name ASC;
END;
$$;

CREATE OR REPLACE FUNCTION platform_list_devices(
    p_token_hash text,
    p_tenant_id uuid
)
RETURNS TABLE(
    id uuid,
    tenant_id uuid,
    branch_id uuid,
    branch_name text,
    device_identifier text,
    display_name text,
    provider text,
    config_json jsonb,
    has_credentials boolean,
    is_active boolean,
    last_sync_at timestamptz,
    last_sync_status text,
    last_seen_at timestamptz,
    created_at timestamptz,
    updated_at timestamptz
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    PERFORM 1 FROM platform_require_session(p_token_hash);

    IF NOT EXISTS (SELECT 1 FROM tenants t WHERE t.id = p_tenant_id) THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    RETURN QUERY
    SELECT
        td.id,
        td.tenant_id,
        td.branch_id,
        b.name::text AS branch_name,
        td.device_identifier,
        td.display_name,
        td.provider,
        td.config_json,
        (td.credentials_encrypted IS NOT NULL AND td.credentials_encrypted <> '') AS has_credentials,
        td.is_active,
        td.last_sync_at,
        td.last_sync_status,
        dh.last_seen_at,
        td.created_at,
        td.updated_at
    FROM tenant_devices td
    LEFT JOIN branches b ON b.id = td.branch_id AND b.tenant_id = td.tenant_id
    LEFT JOIN device_heartbeats dh
        ON dh.tenant_id = td.tenant_id AND dh.device_identifier = td.device_identifier
    WHERE td.tenant_id = p_tenant_id
    ORDER BY td.created_at DESC;
END;
$$;

CREATE OR REPLACE FUNCTION platform_create_device(
    p_token_hash text,
    p_tenant_id uuid,
    p_branch_id uuid,
    p_device_identifier text,
    p_display_name text,
    p_provider text,
    p_config_json jsonb,
    p_credentials_encrypted text
)
RETURNS uuid
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
    v_device_id uuid := gen_random_uuid();
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name INTO v_tenant_name
    FROM tenants t
    WHERE t.id = p_tenant_id;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    IF p_branch_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM branches b WHERE b.id = p_branch_id AND b.tenant_id = p_tenant_id
    ) THEN
        RAISE EXCEPTION 'PLATFORM_NO_BRANCH';
    END IF;

    INSERT INTO tenant_devices (
        id, tenant_id, branch_id, device_identifier, display_name,
        provider, config_json, credentials_encrypted, is_active, created_at, updated_at
    )
    VALUES (
        v_device_id, p_tenant_id, p_branch_id, trim(p_device_identifier), trim(p_display_name),
        upper(trim(p_provider)), COALESCE(p_config_json, '{}'::jsonb),
        NULLIF(p_credentials_encrypted, ''), true, now(), now()
    );

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        'DEVICE_ADDED',
        p_tenant_id,
        v_tenant_name,
        format('%s (%s)', trim(p_display_name), upper(trim(p_provider))),
        now()
    );

    RETURN v_device_id;
END;
$$;

CREATE OR REPLACE FUNCTION platform_update_device(
    p_token_hash text,
    p_tenant_id uuid,
    p_device_id uuid,
    p_branch_id uuid,
    p_display_name text,
    p_config_json jsonb,
    p_credentials_encrypted text,
    p_replace_credentials boolean,
    p_is_active boolean
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
    v_device_name text;
    v_provider text;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name INTO v_tenant_name
    FROM tenants t
    WHERE t.id = p_tenant_id;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    IF p_branch_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM branches b WHERE b.id = p_branch_id AND b.tenant_id = p_tenant_id
    ) THEN
        RAISE EXCEPTION 'PLATFORM_NO_BRANCH';
    END IF;

    UPDATE tenant_devices td
    SET
        branch_id = p_branch_id,
        display_name = COALESCE(NULLIF(trim(p_display_name), ''), td.display_name),
        config_json = COALESCE(p_config_json, td.config_json),
        credentials_encrypted = CASE
            WHEN p_replace_credentials THEN NULLIF(p_credentials_encrypted, '')
            ELSE td.credentials_encrypted
        END,
        is_active = COALESCE(p_is_active, td.is_active),
        updated_at = now()
    WHERE td.id = p_device_id
      AND td.tenant_id = p_tenant_id
    RETURNING td.display_name, td.provider INTO v_device_name, v_provider;

    IF v_device_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_DEVICE';
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        'DEVICE_UPDATED',
        p_tenant_id,
        v_tenant_name,
        format('%s (%s)%s', v_device_name, v_provider, CASE WHEN p_replace_credentials THEN ' [credentials rotated]' ELSE '' END),
        now()
    );
END;
$$;

CREATE OR REPLACE FUNCTION platform_delete_device(
    p_token_hash text,
    p_tenant_id uuid,
    p_device_id uuid
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_admin_id uuid;
    v_admin_name text;
    v_tenant_name text;
    v_device_name text;
    v_provider text;
BEGIN
    SELECT rs.admin_id, rs.admin_name INTO v_admin_id, v_admin_name
    FROM platform_require_session(p_token_hash) rs;

    SELECT t.name INTO v_tenant_name
    FROM tenants t
    WHERE t.id = p_tenant_id;

    IF v_tenant_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_TENANT';
    END IF;

    DELETE FROM tenant_devices td
    WHERE td.id = p_device_id
      AND td.tenant_id = p_tenant_id
    RETURNING td.display_name, td.provider INTO v_device_name, v_provider;

    IF v_device_name IS NULL THEN
        RAISE EXCEPTION 'PLATFORM_NO_DEVICE';
    END IF;

    INSERT INTO platform_events (admin_id, admin_name, action, tenant_id, tenant_name, note, at)
    VALUES (
        v_admin_id,
        v_admin_name,
        'DEVICE_DELETED',
        p_tenant_id,
        v_tenant_name,
        format('%s (%s)', v_device_name, v_provider),
        now()
    );
END;
$$;

CREATE OR REPLACE FUNCTION platform_history(
    p_token_hash text,
    p_tenant_id uuid DEFAULT NULL,
    p_limit integer DEFAULT 50,
    p_offset integer DEFAULT 0
)
RETURNS TABLE(
    id bigint,
    at timestamptz,
    admin_name text,
    action text,
    tenant_id uuid,
    tenant_name text,
    note text,
    total bigint
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
BEGIN
    PERFORM 1 FROM platform_require_session(p_token_hash);

    RETURN QUERY
    SELECT
        e.id,
        e.at,
        e.admin_name,
        e.action,
        e.tenant_id,
        e.tenant_name,
        e.note,
        COUNT(*) OVER () AS total
    FROM platform_events e
    WHERE (p_tenant_id IS NULL OR e.tenant_id = p_tenant_id)
    ORDER BY e.at DESC, e.id DESC
    LIMIT LEAST(GREATEST(p_limit, 1), 100)
    OFFSET GREATEST(p_offset, 0);
END;
$$;
"""

_GRANTS_SQL = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'apms_app') THEN
        REVOKE ALL ON TABLE platform_admins FROM apms_app;
        REVOKE ALL ON TABLE platform_sessions FROM apms_app;
        REVOKE ALL ON TABLE platform_events FROM apms_app;
        REVOKE ALL ON TABLE password_setup_tokens FROM apms_app;

        ALTER TABLE tenant_devices ENABLE ROW LEVEL SECURITY;
        DROP POLICY IF EXISTS tenant_devices_tenant_isolation ON tenant_devices;
        CREATE POLICY tenant_devices_tenant_isolation ON tenant_devices
            USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid);
        GRANT SELECT, UPDATE ON TABLE tenant_devices TO apms_app;

        GRANT EXECUTE ON FUNCTION platform_require_session(text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_find_admin(text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_create_session(uuid, text, timestamptz) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_delete_session(text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_me(text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_list_tenants(text, text, text, uuid, integer, integer) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_tenant_setup(text, uuid) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_update_tenant(text, uuid, text, text, boolean, text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_set_suspended(text, uuid, boolean, text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_record_added(text, uuid) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_record_invite_sent(text, uuid, text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_list_branches(text, uuid) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_list_devices(text, uuid) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_create_device(text, uuid, uuid, text, text, text, jsonb, text) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_update_device(text, uuid, uuid, uuid, text, jsonb, text, boolean, boolean) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_delete_device(text, uuid, uuid) TO apms_app;
        GRANT EXECUTE ON FUNCTION platform_history(text, uuid, integer, integer) TO apms_app;
    END IF;
END;
$$;
"""

_DROP_FUNCTIONS_SQL = """
DROP FUNCTION IF EXISTS platform_history(text, uuid, integer, integer);
DROP FUNCTION IF EXISTS platform_delete_device(text, uuid, uuid);
DROP FUNCTION IF EXISTS platform_update_device(text, uuid, uuid, uuid, text, jsonb, text, boolean, boolean);
DROP FUNCTION IF EXISTS platform_create_device(text, uuid, uuid, text, text, text, jsonb, text);
DROP FUNCTION IF EXISTS platform_list_devices(text, uuid);
DROP FUNCTION IF EXISTS platform_list_branches(text, uuid);
DROP FUNCTION IF EXISTS platform_record_invite_sent(text, uuid, text);
DROP FUNCTION IF EXISTS platform_record_added(text, uuid);
DROP FUNCTION IF EXISTS platform_set_suspended(text, uuid, boolean, text);
DROP FUNCTION IF EXISTS platform_update_tenant(text, uuid, text, text, boolean, text);
DROP FUNCTION IF EXISTS platform_tenant_setup(text, uuid);
DROP FUNCTION IF EXISTS platform_list_tenants(text, text, text, uuid, integer, integer);
DROP FUNCTION IF EXISTS platform_me(text);
DROP FUNCTION IF EXISTS platform_delete_session(text);
DROP FUNCTION IF EXISTS platform_create_session(uuid, text, timestamptz);
DROP FUNCTION IF EXISTS platform_find_admin(text);
DROP FUNCTION IF EXISTS platform_require_session(text);
"""


def upgrade() -> None:
    op.add_column(
        "tenants",
        sa.Column("is_suspended", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("tenants", sa.Column("suspended_reason", sa.Text(), nullable=True))
    op.add_column("tenants", sa.Column("suspended_at", sa.DateTime(timezone=True), nullable=True))

    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )

    op.create_table(
        "password_setup_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_password_setup_tokens_user_id", "password_setup_tokens", ["user_id"])

    op.create_table(
        "tenant_devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "branch_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("branches.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("device_identifier", sa.Text(), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column(
            "config_json",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("credentials_encrypted", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_status", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "device_identifier", name="uq_tenant_device_identifier"),
    )
    op.create_index("ix_tenant_devices_tenant_id", "tenant_devices", ["tenant_id"])

    op.create_table(
        "platform_admins",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("full_name", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )

    op.create_table(
        "platform_sessions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "admin_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("platform_admins.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_platform_sessions_admin_id", "platform_sessions", ["admin_id"])

    op.create_table(
        "platform_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "admin_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("platform_admins.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("admin_name", sa.Text(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tenant_name", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
    )
    op.create_index("ix_platform_events_at", "platform_events", [sa.text("at DESC")])
    op.create_index("ix_platform_events_tenant_id", "platform_events", ["tenant_id"])

    for stmt in _FUNCTIONS_SQL.split("$$;"):
        sql = stmt.strip()
        if sql:
            op.execute(f"{sql}\n$$;")
    op.execute(_GRANTS_SQL)


def downgrade() -> None:
    for stmt in _DROP_FUNCTIONS_SQL.split(";"):
        sql = stmt.strip()
        if sql:
            op.execute(f"{sql};")
    op.drop_index("ix_platform_events_tenant_id", table_name="platform_events")
    op.drop_index("ix_platform_events_at", table_name="platform_events")
    op.drop_table("platform_events")
    op.drop_index("ix_platform_sessions_admin_id", table_name="platform_sessions")
    op.drop_table("platform_sessions")
    op.drop_table("platform_admins")
    op.drop_index("ix_tenant_devices_tenant_id", table_name="tenant_devices")
    op.drop_table("tenant_devices")
    op.drop_index("ix_password_setup_tokens_user_id", table_name="password_setup_tokens")
    op.drop_table("password_setup_tokens")
    op.drop_column("users", "token_version")
    op.drop_column("tenants", "suspended_at")
    op.drop_column("tenants", "suspended_reason")
    op.drop_column("tenants", "is_suspended")

