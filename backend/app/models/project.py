from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field


def generate_uuid() -> str:
    """Generates a unique string identifier for projects."""
    return str(uuid4())


def get_current_utc() -> datetime:
    """Returns the current UTC datetime."""
    return datetime.now(timezone.utc)


class ProjectBase(BaseModel):
    """Base fields shared across project creation and responses."""
    project_name: str = Field(
        ...,
        min_length=1,
        max_length=120,
        description="Title of the industrial engineering R&D project",
        examples=["Autonomous Material Handling AGV Chassis Redesign"],
    )
    engineering_domain: Optional[str] = Field(
        default=None,
        max_length=100,
        description="Engineering domain or discipline (e.g., Mechanical, Robotics, Thermal)",
        examples=["Robotics & Automation"],
    )
    engineering_brief: Optional[str] = Field(
        default=None,
        description="Detailed project brief, problem statement, or preliminary specifications",
        examples=["Design a low-profile AGV chassis capable of 500kg payload with IP65 ingress protection."],
    )
    budget: Optional[float] = Field(
        default=None,
        ge=0,
        description="Target development/production budget in USD (optional)",
        examples=[25000.0],
    )


class ProjectCreate(ProjectBase):
    """Payload schema when creating a new engineering project.
    
    All specialized details are optional to avoid forcing the user 
    to provide information they might not yet have.
    """
    pass


class ProjectSummary(BaseModel):
    """Lightweight summary schema for listing projects efficiently in UI tables."""
    project_id: str
    project_name: str
    engineering_domain: Optional[str] = None
    status: str
    created_at: datetime
    updated_at: datetime


class ProjectResponse(ProjectBase):
    """Comprehensive schema returned when creating or retrieving a project."""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    project_id: str = Field(default_factory=generate_uuid)
    status: str = Field(
        default="draft",
        description="Project lifecycle status (e.g., draft, analyzed, completed)",
    )
    created_at: datetime = Field(default_factory=get_current_utc)
    updated_at: datetime = Field(default_factory=get_current_utc)
