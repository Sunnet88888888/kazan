"""Protect ledger and audit history against accidental modification."""
from alembic import op

revision = '002'
down_revision = '001'


def upgrade():
    op.execute("""
        CREATE FUNCTION prevent_history_change() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'History records are immutable';
        END;
        $$ LANGUAGE plpgsql
    """)
    for table in ['ledger_entries', 'audit_events']:
        op.execute(f'CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION prevent_history_change()')


def downgrade():
    for table in ['ledger_entries', 'audit_events']:
        op.execute(f'DROP TRIGGER immutable_history ON {table}')
    op.execute('DROP FUNCTION prevent_history_change()')
