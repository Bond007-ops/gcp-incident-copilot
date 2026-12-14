"""Read-only, parameterized vector retrieval over a single configured table."""

import json
import math
import os
import re
from dataclasses import dataclass

import httpx
from google import genai
from google.api_core.exceptions import GoogleAPIError
from google.auth.exceptions import GoogleAuthError
from google.cloud import bigquery
from google.genai import errors, types

DIMENSIONS = 768


@dataclass(frozen=True)
class Settings:
    project: str
    dataset: str = "code_assist_bugs"
    table: str = "known_bugs"
    region: str = "us-central1"
    model: str = "text-embedding-004"

    def __post_init__(self):
        # BigQuery parameters represent values, not table identifiers.
        if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", self.project):
            raise ValueError("Invalid Google Cloud project ID")
        if not all(
            re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", part)
            for part in (self.dataset, self.table)
        ):
            raise ValueError("Invalid BigQuery dataset or table name")

    @classmethod
    def from_env(cls):
        return cls(
            project=os.environ["GOOGLE_CLOUD_PROJECT"],
            dataset=os.getenv("BQ_DATASET", cls.dataset),
            table=os.getenv("BQ_TABLE", cls.table),
            region=os.getenv("BQ_LOCATION", cls.region),
            model=os.getenv("EMBEDDING_MODEL", cls.model),
        )

    @property
    def table_id(self) -> str:
        return f"{self.project}.{self.dataset}.{self.table}"


def validate_vector(values: list[float]) -> list[float]:
    if len(values) != DIMENSIONS or not all(math.isfinite(v) for v in values) or not any(values):
        raise ValueError(f"Expected a finite non-zero {DIMENSIONS}-dimensional embedding")
    return values


def embed(text: str, settings: Settings, *, document: bool = False) -> list[float]:
    task = "RETRIEVAL_DOCUMENT" if document else "RETRIEVAL_QUERY"
    with genai.Client(
        vertexai=True,
        project=settings.project,
        location=settings.region,
        http_options=types.HttpOptions(timeout=20000),
    ) as client:
        result = client.models.embed_content(
            model=settings.model,
            contents=text,
            config=types.EmbedContentConfig(task_type=task, output_dimensionality=DIMENSIONS),
        )
    if not result.embeddings or not result.embeddings[0].values:
        raise ValueError("Embedding response was empty")
    return validate_vector(list(result.embeddings[0].values))


def nearest(client: bigquery.Client, settings: Settings, vector: list[float]) -> list[dict]:
    sql = f"""
    SELECT base.bug_id, base.title, base.description, base.resolution, distance
    FROM VECTOR_SEARCH(
      TABLE `{settings.table_id}`,
      'description_embedding',
      (SELECT @query_embedding AS description_embedding),
      top_k => 3, distance_type => 'COSINE'
    )
    ORDER BY distance ASC, base.bug_id
    """
    options = bigquery.QueryJobConfig(
        query_parameters=[
            bigquery.ArrayQueryParameter("query_embedding", "FLOAT64", validate_vector(vector))
        ]
    )
    job = client.query(sql, job_config=options, location=settings.region)
    return [dict(row) for row in job.result(timeout=30)]


def find_similar_bugs(query: str) -> str:
    """Find the three closest documented incidents for a short description of symptoms."""
    if not query.strip():
        return "No symptoms supplied."
    try:
        settings = Settings.from_env()
        vector = embed(query.strip()[:2000], settings)
        with bigquery.Client(project=settings.project, location=settings.region) as client:
            rows = nearest(client, settings, vector)
        return json.dumps(rows, ensure_ascii=False) if rows else "No matching bugs."
    except (ValueError, GoogleAPIError, GoogleAuthError, errors.APIError, httpx.HTTPError, OSError):
        return "Bug search unavailable. No fix has been verified."
