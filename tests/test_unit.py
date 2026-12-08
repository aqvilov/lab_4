from unittest.mock import Mock

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.main import find
from app.models import Project
from app.schemas import Manifest, ProjectInput, Publication


def test_project_name_is_normalized():
    assert ProjectInput(name="  demo  ").name == "demo"


def test_find_returns_existing_project():
    project = Project(id=12, name="demo")
    db = Mock()
    db.get.return_value = project
    assert find(db, Project, 12) is project
    db.get.assert_called_once_with(Project, 12)


def test_project_rejects_empty_name_and_wrong_type():
    for name in ("  ", 42):
        with pytest.raises(ValidationError):
            ProjectInput(name=name)


def test_find_reports_missing_project():
    db = Mock()
    db.get.return_value = None
    with pytest.raises(HTTPException) as exc:
        find(db, Project, 99)
    assert exc.value.status_code == 404


def test_project_name_length_boundary():
    assert len(ProjectInput(name="a" * 80).name) == 80
    with pytest.raises(ValidationError):
        ProjectInput(name="a" * 81)


def test_publication_keeps_author_and_ordered_manifest():
    publication = Publication(author=" operator ", manifest={
        "release": "v1", "steps": ["install", "verify"],
    })
    assert publication.author == "operator"
    assert publication.manifest.model_dump() == {"release": "v1", "steps": ["install", "verify"]}


def test_manifest_release_length_boundary():
    assert len(Manifest(release="a" * 48, steps=["install"]).release) == 48
    with pytest.raises(ValidationError):
        Manifest(release="a" * 49, steps=["install"])
