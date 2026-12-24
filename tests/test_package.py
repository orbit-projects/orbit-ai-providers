# Copyright 2026-present Orbit Contributors.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      https://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Package-level smoke checks."""

import tomllib
from pathlib import Path

from orbit_ai_providers import __version__


def test_package_version_is_declared() -> None:
    assert __version__ == "0.1.0a1"


def test_project_urls_use_the_organization_repository() -> None:
    project = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )["project"]
    base = "https://github.com/orbit-projects/orbit-ai-providers"

    assert project["urls"]["Source"] == base
    assert project["urls"]["Issues"] == f"{base}/issues"
    assert project["urls"]["Documentation"] == f"{base}/tree/main/docs"
