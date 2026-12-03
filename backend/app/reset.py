"""Explicit destructive reset for a disposable demo database."""
import argparse
import os
import subprocess

parser = argparse.ArgumentParser(description='Delete all demo data and recreate the seeded database')
parser.add_argument('--confirm-delete-demo-data', action='store_true', required=True)
parser.parse_args()
if os.getenv('DEMO_MODE') != 'true':
    raise SystemExit('Reset is permitted only with DEMO_MODE=true')
subprocess.run(['alembic', 'downgrade', 'base'], check=True)
subprocess.run(['alembic', 'upgrade', 'head'], check=True)
subprocess.run(['python', '-m', 'app.seed'], check=True)
