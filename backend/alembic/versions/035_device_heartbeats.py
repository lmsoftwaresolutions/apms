"""Remember when each terminal was last seen and whether its clock drifted.

Revision ID: 035_device_heartbeats
Revises: 034_holiday_updated_at
Create Date: 2026-12-16
"""

from alembic import op

revision = "035_device_heartbeats"
down_revision = "034_holiday_updated_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE device_heartbeats (
          id uuid PRIMARY KEY,
          tenant_id uuid NOT NULL REFERENCES tenants(id),
          device_identifier varchar(100) NOT NULL,
          source varchar(50) NOT NULL DEFAULT 'UNKNOWN',
          last_seen_at timestamptz NOT NULL,
          last_punch_at timestamptz,
          clock_drift boolean NOT NULL DEFAULT false,
          drift_seconds integer,
          updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT uq_device_heartbeat_identity UNIQUE (tenant_id, device_identifier)
        )
        """
    )
    op.execute("ALTER TABLE device_heartbeats ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE device_heartbeats FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_device_heartbeats ON device_heartbeats
        FOR ALL
        USING (
          tenant_id = CASE
            WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{36}$'
            THEN current_setting('app.current_tenant_id', true)::uuid
            ELSE NULL
          END
        )
        WITH CHECK (
          tenant_id = CASE
            WHEN current_setting('app.current_tenant_id', true) ~ '^[0-9a-fA-F-]{36}$'
            THEN current_setting('app.current_tenant_id', true)::uuid
            ELSE NULL
          END
        )
        """
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON device_heartbeats TO apms_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS device_heartbeats")
