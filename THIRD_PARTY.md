# Third-party notices

The ADK service adapters and Agents CLI manifests in `agents/` and the GKE Terraform configuration in `agents/bq-agent/deployment/` are derived from the Google Agents CLI 1.18.0 Python ADK templates, copyright 2026 Google LLC. See the [CLI distribution](https://pypi.org/project/google-agents-cli/1.18.0/) and the included [Apache License 2.0](third_party/agents-cli-LICENSE.txt).

This repository adapts the templates for private networking, dataset-scoped access, A2A identity forwarding, shared sessions and a smaller build context. Changes to the templates are identified in the corresponding files. Third-party dependencies retain their respective licenses. The examples and document text in `samples/` are synthetic.
