from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Release = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}$")]
Host = Literal["lab-a", "lab-b", "lab-offline"]
Step = Literal["install", "verify"]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class ProjectInput(Schema):
    name: Name


class ProjectView(ProjectInput):
    id: int


class Manifest(Schema):
    release: Release
    steps: list[Step] = Field(min_length=1, max_length=2)

    @field_validator("steps")
    @classmethod
    def check_order(cls, steps):
        if len(set(steps)) != len(steps) or steps == ["verify", "install"]:
            raise ValueError("use unique steps; install must precede verify")
        return steps


class Publication(Schema):
    author: Name
    manifest: Manifest


class VersionView(Publication):
    id: int
    project_id: int
    created_at: datetime


class PlanInput(Schema):
    version_id: int = Field(gt=0)
    environment: Literal["lab"] = "lab"
    hosts: list[Host] = Field(min_length=1, max_length=3)

    @field_validator("hosts")
    @classmethod
    def unique_hosts(cls, hosts):
        if len(hosts) != len(set(hosts)):
            raise ValueError("each host must appear once")
        return sorted(hosts)


class PlanView(PlanInput):
    id: int


class EventView(Schema):
    host: str
    step: str
    status: str
    exit_code: int | None
    occurred_at: datetime


class RunView(Schema):
    id: int
    plan: PlanView
    source_run_id: int | None
    status: str
    events: list[EventView]

