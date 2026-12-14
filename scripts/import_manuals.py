"""Create a global Vertex AI Search datastore and wait for an incremental content import."""

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request

API = "https://discoveryengine.googleapis.com/v1"


def request(project, path, body=None):
    token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
    payload = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f"{API}/{path}",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "X-Goog-User-Project": project,
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=45) as response:
        return json.load(response)


def wait(project, operation, timeout=1800):
    deadline = time.monotonic() + timeout
    while not operation.get("done"):
        if time.monotonic() >= deadline:
            raise TimeoutError("Import still running. Inspect the operation in the Cloud console.")
        time.sleep(10)
        operation = request(project, operation["name"])
    if "error" in operation:
        raise RuntimeError(operation["error"].get("message", "Operation failed"))
    return operation


def import_content(project, store, bucket):
    if not re.fullmatch(r"[a-z0-9-]+", store):
        raise ValueError("Invalid datastore ID")
    parent = f"projects/{project}/locations/global/collections/default_collection/dataStores"
    path = f"{parent}/{store}"
    try:
        request(project, path)
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        wait(
            project,
            request(
                project,
                f"{parent}?dataStoreId={store}",
                {
                    "displayName": "Code manuals",
                    "industryVertical": "GENERIC",
                    "solutionTypes": ["SOLUTION_TYPE_SEARCH"],
                    "contentConfig": "CONTENT_REQUIRED",
                },
            ),
        )
    job = request(
        project,
        f"{path}/branches/0/documents:import",
        {
            "reconciliationMode": "INCREMENTAL",
            "gcsSource": {"inputUris": [f"gs://{bucket}/code_manuals/*"], "dataSchema": "content"},
        },
    )
    outcome = wait(project, job)
    meta, result = outcome.get("metadata", {}), outcome.get("response", {})
    if int(meta.get("failureCount", 0)) or result.get("errorSamples"):
        raise RuntimeError("Some files failed to import. Check the datastore's activity page.")
    print(f"Import completed. Successful documents: {meta.get('successCount', 'see console')}")


if __name__ == "__main__":
    import_content(os.environ["PROJECT_ID"], os.environ["DATASTORE_ID"], os.environ["BUCKET"])
