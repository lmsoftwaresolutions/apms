"""Map a device PIN to an employee when it is not the employee code.

Revision ID: 026_device_user_map
Revises: 025_leave_table_grants
Create Date: 2026-12-09
"""

from alembic import op

revision = "026_device_user_map"
down_revision = "025_leave_table_grants"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE device_user_map (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          tenant_id uuid NOT NULL REFERENCES tenants(id),
          device_identifier varchar(100) NOT NULL DEFAULT '',
          vendor_user_id varchar(50) NOT NULL,
          employee_id uuid NOT NULL,
          created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
          CONSTRAINT uq_device_user_map_pin UNIQUE (tenant_id, device_identifier, vendor_user_id),
          CONSTRAINT fk_device_user_employee FOREIGN KEY (tenant_id, employee_id)
            REFERENCES employees (tenant_id, id) ON DELETE RESTRICT
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_device_user_map_pin ON device_user_map (tenant_id, vendor_user_id)"
    )
    op.execute("ALTER TABLE device_user_map ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE device_user_map FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_device_user_map ON device_user_map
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
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON device_user_map TO apms_app"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS device_user_map")
