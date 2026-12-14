#!/usr/bin/env bash
# The five projects intentionally use the same Python package name in separate images.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHON_DOTENV_DISABLED=1 GOOGLE_CLOUD_PROJECT=example-project GOOGLE_CLOUD_LOCATION=global
export GOOGLE_GENAI_USE_VERTEXAI=true
unset GOOGLE_API_KEY GEMINI_API_KEY GOOGLE_CLOUD_AGENT_ENGINE_ID MEMORY_BANK_ID
export GOOGLE_APPLICATION_CREDENTIALS="$PWD/.no-credentials"
for service in agents/*-agent agents/code-assistant; do
  echo "Testing $service"
  (
    cd "$service"
    uv lock --check
    uv run --frozen python -m pytest -q -c pyproject.toml tests ../../tests/test_service.py
  )
done
python3 -m unittest discover -s tests -p 'test_setup.py'
