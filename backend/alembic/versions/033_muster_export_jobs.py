"""Store a queued muster file until the worker has built it.

Revision ID: 033_muster_export_jobs
Revises: 032_leave_txn_lop_reversal
Create Date: 2026-12-15
"""

from alembic import op

revision = "033_muster_export_jobs"
down_revision = "032_leave_txn_lop_reversal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE muster_export_jobs (
          id uuid PRIMARY KEY,
          tenant_id uuid NOT NULL REFERENCES tenants(id),
          request_key varchar(200) NOT NULL,
          calendar_year integer NOT NULL,
          calendar_month integer NOT NULL,
          export_format varchar(8) NOT NULL,
          template varchar(20) NOT NULL,
          department_id uuid,
          branch_id uuid,
          status varchar(16) NOT NULL,
          filename varchar(200) NOT NULL,
          media_type varchar(120) NOT NULL,
          content bytea,
          error_detail varchar(2000),
          created_at timestamptz NOT NULL,
          updated_at timestamptz NOT NULL,
          CONSTRAINT uq_muster_export_request UNIQUE (tenant_id, request_key)
        )
        """
    )
    op.execute("ALTER TABLE muster_export_jobs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE muster_export_jobs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_isolation_muster_export_jobs ON muster_export_jobs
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
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON muster_export_jobs TO apms_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS muster_export_jobs")
