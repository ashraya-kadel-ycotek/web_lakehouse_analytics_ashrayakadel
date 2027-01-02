FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/home/analyst

COPY agent/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Install the DuckDB extensions at build time, so a start needs no download.
RUN mkdir -p "$HOME" \
    && python -c "import duckdb; db = duckdb.connect(); [db.install_extension(name) for name in ('httpfs', 'postgres', 'ducklake')]" \
    && chmod -R a+rX "$HOME"

WORKDIR /app/agent
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8082"]
