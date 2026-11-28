from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.config import settings
from app.api.projects import router as projects_router
from app.api.documents import router as documents_router
from app.api.analysis import router as analysis_router

# Initialize FastAPI application
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="AI-assisted Industrial Engineering R&D Acceleration Platform API.",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)

# Configure Cross-Origin Resource Sharing (CORS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API Routers
app.include_router(projects_router, prefix=settings.API_PREFIX)
app.include_router(documents_router)
app.include_router(analysis_router)


@app.get(
    "/api/health",
    tags=["System"],
    summary="Check API and Service Health",
)
def health_check():
    """System health endpoint.
    
    Verifies that the backend is active and reports whether Gemini AI
    is configured, without exposing any secret keys.
    """
    return {
        "status": "healthy",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "gemini_configured": settings.is_gemini_configured,
        "gemini_model": settings.GEMINI_MODEL,
        "storage": "json_file_store",
    }
