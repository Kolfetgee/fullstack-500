from typing import Literal

from pydantic import BaseModel, ConfigDict


class DatabaseHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["connected", "unavailable"]
    available: bool
    dialect: str = "postgresql"


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["ok", "degraded"]
    service: str
    project_name: str
    version: str
    architecture_version: str
    database: DatabaseHealth
