.PHONY: demo test lint validate

demo:
	cd agents/code-assistant && uv run --frozen --no-dev python -m demo

test:
	bash scripts/check.sh

lint:
	uvx ruff@0.15.20 check agents scripts tests
	uvx ruff@0.15.20 format --check agents scripts tests
	shellcheck -x scripts/*.sh

validate:
	terraform -chdir=agents/bq-agent/deployment/terraform/single-project fmt -check
	terraform -chdir=agents/bq-agent/deployment/terraform/single-project init -backend=false -input=false
	terraform -chdir=agents/bq-agent/deployment/terraform/single-project validate
