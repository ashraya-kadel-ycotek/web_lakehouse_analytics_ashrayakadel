"""Write the Airflow admin password file from AIRFLOW_ADMIN_PASSWORD."""

import json
import os
from pathlib import Path

passwords = json.dumps({"admin": os.environ["AIRFLOW_ADMIN_PASSWORD"]})
password_file = Path("/opt/airflow/config/simple_auth_manager_passwords.json")

# Restrict access before the password is written.
password_file.touch()
password_file.chmod(0o600)
password_file.write_text(passwords)
