import json
from unittest.mock import Mock

import httpx
import pytest
from app import search
from google.api_core.exceptions import Forbidden, NotFound

from scripts import seed_bugs

CONFIG = search.Settings("example-project")
VECTOR = [0.01] * 768


@pytest.mark.parametrize(
    "bad", [[], [0.0] * 768, [1.0] * 767, [float("nan")] * 768, [float("inf")] * 768]
)
def test_reject_malformed_vector(bad):
    with pytest.raises(ValueError):
        search.validate_vector(bad)


@pytest.mark.parametrize("field", ["project", "dataset", "table"])
def test_identifier_validation(field):
    with pytest.raises(ValueError):
        search.Settings(**{"project": "example-project", field: "bad` table"})


def test_bigquery_uses_bound_vector():
    client = Mock()
    client.query.return_value.result.return_value = [{"bug_id": "BUG-1020", "distance": 0.07}]
    hits = search.nearest(client, CONFIG, VECTOR)
    assert hits[0]["bug_id"] == "BUG-1020"
    (sql,) = client.query.call_args.args
    assert "VECTOR_SEARCH" in sql and CONFIG.table_id in sql and "@query_embedding" in sql
    assert "top_k => 3" in sql and "COSINE" in sql and "0.01" not in sql
    (param,) = client.query.call_args.kwargs["job_config"].query_parameters
    assert param.name == "query_embedding" and param.values == VECTOR


def test_error_does_not_leak_details(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", CONFIG.project)
    monkeypatch.setattr(search, "embed", Mock(side_effect=Forbidden("sensitive detail")))
    assert "No symptoms" in search.find_similar_bugs(" ")
    output = search.find_similar_bugs("timeout")
    assert "unavailable" in output and "sensitive" not in output


def test_seed_refuses_existing_table():
    client = Mock()
    with pytest.raises(FileExistsError):
        seed_bugs.seed(client, CONFIG)
    client.load_table_from_json.assert_not_called()


def test_seed_loads_vectors_in_document_mode(monkeypatch):
    client = Mock()
    client.get_table.side_effect = NotFound("fresh project")
    client.create_dataset.return_value.location = "US-CENTRAL1"
    count = len(json.loads(seed_bugs.SAMPLES.read_text()))
    client.load_table_from_json.return_value.output_rows = count
    embed = Mock(return_value=VECTOR)
    monkeypatch.setattr(seed_bugs, "embed", embed)
    assert seed_bugs.seed(client, CONFIG) == count
    assert all(c.kwargs["document"] for c in embed.call_args_list)
    args = client.load_table_from_json.call_args
    assert args.kwargs["job_config"].write_disposition == "WRITE_EMPTY"
    assert len(args.args[0][0]["description_embedding"]) == 768


def test_embedding_transport_timeout_is_safe(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", CONFIG.project)
    monkeypatch.setattr(search, "embed", Mock(side_effect=httpx.ReadTimeout("internal endpoint")))
    output = search.find_similar_bugs("memory leak")
    assert "unavailable" in output and "internal endpoint" not in output
