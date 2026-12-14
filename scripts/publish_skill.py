"""Create the standalone Agent Registry skill from a root-level SKILL.md."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

NAME = "using-developer-knowledge-mcp"
SOURCE = (
    Path(__file__).resolve().parents[1] / "agents/code-assistant/app/skills" / NAME / "SKILL.md"
)


def publish():
    with TemporaryDirectory() as directory:
        archive = Path(directory) / "skill.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED) as bundle:
            bundle.write(SOURCE, "SKILL.md")
        subprocess.run(
            [
                "gcloud",
                "agent-registry",
                "skills",
                "create",
                NAME,
                "--project",
                os.environ["PROJECT_ID"],
                "--location",
                os.environ["SKILL_REGISTRY_LOCATION"],
                "--display-name",
                "Verify Google developer documentation",
                "--description",
                "Look up official product behavior and cite the relevant document.",
                "--target-state=active",
                "--payload",
                str(archive),
            ],
            check=True,
        )


if __name__ == "__main__":
    publish()
