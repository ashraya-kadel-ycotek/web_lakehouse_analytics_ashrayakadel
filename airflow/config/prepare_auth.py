import json
import os
from pathlib import Path

password = os.environ.get("AIRFLOW_ADMIN_PASSWORD")

if not password:
    raise RuntimeError("AIRFLOW_ADMIN_PASSWORD is not set.")

password_file = Path(
    "/opt/airflow/config/simple_auth_manager_passwords.json"
)

password_file.parent.mkdir(parents=True, exist_ok=True)

temporary_file = password_file.with_suffix(".tmp")
temporary_file.write_text(
    json.dumps({"admin": password}) + "\n",
    encoding="utf-8",
)
os.chmod(temporary_file, 0o600)
temporary_file.replace(password_file)

print("Airflow admin password file prepared.")
