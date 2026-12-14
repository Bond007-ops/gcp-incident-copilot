"""Create a fresh regional example table. Existing tables are never overwritten."""

import json
from pathlib import Path

from app.search import Settings, embed
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

SAMPLES = Path(__file__).resolve().parents[3] / "samples" / "bugs.json"
SCHEMA = [
    *(
        bigquery.SchemaField(name, "STRING", mode="REQUIRED")
        for name in ("bug_id", "title", "description", "resolution")
    ),
    bigquery.SchemaField("description_embedding", "FLOAT64", mode="REPEATED"),
]


def seed(client: bigquery.Client, settings: Settings) -> int:
    try:
        client.get_table(settings.table_id)
    except NotFound:
        pass
    else:
        raise FileExistsError(f"Choose a new BQ_TABLE. {settings.table_id} exists.")
    dataset = bigquery.Dataset(f"{settings.project}.{settings.dataset}")
    dataset.location = settings.region
    existing = client.create_dataset(dataset, exists_ok=True)
    if existing.location.casefold() != settings.region.casefold():
        raise ValueError("Dataset region must match BQ_LOCATION")

    rows = json.loads(SAMPLES.read_text(encoding="utf-8"))
    for row in rows:
        row["description_embedding"] = embed(row["description"], settings, document=True)
    load_config = bigquery.LoadJobConfig(
        schema=SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_EMPTY,
        create_disposition=bigquery.CreateDisposition.CREATE_IF_NEEDED,
    )
    job = client.load_table_from_json(
        rows, settings.table_id, job_config=load_config, location=settings.region
    )
    job.result(timeout=120)
    if job.output_rows != len(rows):
        raise RuntimeError("Unexpected row count after load")
    return job.output_rows


if __name__ == "__main__":
    config = Settings.from_env()
    with bigquery.Client(project=config.project, location=config.region) as bq:
        print(f"Loaded {seed(bq, config)} examples into {config.table_id} using {config.model}.")
