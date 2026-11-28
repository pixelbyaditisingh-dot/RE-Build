from typing import List
from fastapi import APIRouter, HTTPException, status
from app.models.project import ProjectCreate, ProjectResponse, ProjectSummary
from app.services.project_store import project_store

router = APIRouter(prefix="/projects", tags=["Projects"])


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new engineering project",
)
def create_project(payload: ProjectCreate) -> ProjectResponse:
    """Creates a new project record and returns the initial draft state."""
    return project_store.create(payload)


@router.get(
    "",
    response_model=List[ProjectSummary],
    summary="List all engineering projects",
)
def list_projects() -> List[ProjectSummary]:
    """Returns a list of all existing projects with high-level summary info."""
    return project_store.list_all()


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Get project details by ID",
)
def get_project(project_id: str) -> ProjectResponse:
    """Retrieves full details for a specific project."""
    project = project_store.get_by_id(project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' not found",
        )
    return project
