import logging
from typing import List

from fastapi import APIRouter, HTTPException, status
from app.models.analysis import (
    AnalysisRecord,
    AnalysisRequest,
    AnalysisSummary,
)
from app.services.analysis_service import AnalysisServiceError, analysis_service
from app.services.analysis_store import analysis_store
from app.services.gemini_service import (
    GeminiConfigError,
    GeminiNetworkError,
    GeminiRateLimitError,
    GeminiResponseError,
    GeminiServiceError,
)
from app.services.project_store import project_store

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Engineering Analysis"])


@router.post(
    "/api/projects/{project_id}/analysis",
    response_model=AnalysisRecord,
    status_code=status.HTTP_201_CREATED,
    summary="Run full unified AI engineering analysis for a project",
)
def run_project_analysis(project_id: str, payload: AnalysisRequest) -> AnalysisRecord:
    """Triggers an end-to-end engineering analysis in ONE unified Gemini request.
    
    Generates requirements, existing system analysis, gap analysis, subsystem
    architecture, BOM, cost estimation, risks, feasibility, and assumptions.
    """
    try:
        record = analysis_service.run_analysis(
            project_id=project_id,
            engineering_brief=payload.engineering_brief,
            document_ids=payload.document_ids,
        )
        return record
    except AnalysisServiceError as e:
        raise HTTPException(status_code=e.status_code, detail=e.message)
    except GeminiConfigError as e:
        logger.error(f"Gemini configuration error: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured. Please ensure GEMINI_API_KEY is set in backend/.env.",
        )
    except GeminiRateLimitError as e:
        logger.warning(f"Gemini quota/rate limit: {e}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="AI service rate limit or quota exceeded. Please retry after a brief delay.",
        )
    except GeminiNetworkError as e:
        logger.error(f"Gemini network error: {e}")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Network error communicating with Google AI service. Please verify internet connection.",
        )
    except GeminiResponseError as e:
        logger.error(f"Gemini response parsing error: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"AI model produced an unparseable or invalid response: {e.message}",
        )
    except GeminiServiceError as e:
        logger.error(f"Gemini generic error: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An error occurred while running the AI engineering pipeline.",
        )
    except Exception as e:
        logger.error(f"Unexpected error during project analysis: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Internal server error during analysis generation.",
        )


@router.get(
    "/api/projects/{project_id}/analyses",
    response_model=List[AnalysisSummary],
    summary="List all historical analyses for a project",
)
def list_project_analyses(project_id: str) -> List[AnalysisSummary]:
    """Retrieves summaries of all analysis runs associated with the project."""
    project = project_store.get_by_id(project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' not found.",
        )
    return analysis_store.list_by_project(project_id)


@router.get(
    "/api/analyses/{analysis_id}",
    response_model=AnalysisRecord,
    summary="Get full analysis details by analysis ID",
)
def get_analysis_by_id(analysis_id: str) -> AnalysisRecord:
    """Retrieves full analysis record including complete BOM, architecture, and risks."""
    record = analysis_store.get_by_id(analysis_id)
    if not record:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis with ID '{analysis_id}' not found.",
        )
    return record


@router.get(
    "/api/projects/{project_id}/analysis/latest",
    response_model=AnalysisRecord,
    summary="Get latest full analysis for a project",
)
def get_latest_project_analysis(project_id: str) -> AnalysisRecord:
    """Retrieves the most recent full engineering analysis for the specified project."""
    project = project_store.get_by_id(project_id)
    if not project:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with ID '{project_id}' not found.",
        )
    latest = analysis_store.get_latest_by_project(project_id)
    if not latest:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No analysis has been generated yet for project '{project_id}'.",
        )
    return latest
