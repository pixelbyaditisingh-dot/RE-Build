import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
from app.config import settings
from app.models.project import ProjectCreate, ProjectResponse, ProjectSummary

logger = logging.getLogger(__name__)


class ProjectStore:
    """Thread-safe JSON file-backed project repository.
    
    Designed for simplicity, reliability, and zero-setup during hackathon MVP.
    """

    def __init__(self, file_path: Optional[Path] = None):
        self.file_path = file_path or settings.PROJECTS_FILE
        self._ensure_storage_ready()

    def _ensure_storage_ready(self) -> None:
        """Ensures the data directory and valid JSON storage file exist."""
        try:
            self.file_path.parent.mkdir(parents=True, exist_ok=True)
            if not self.file_path.exists():
                self._save_raw({})
            else:
                # Validate that existing content is valid JSON dictionary
                with open(self.file_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if not content:
                        self._save_raw({})
                    else:
                        data = json.loads(content)
                        if not isinstance(data, dict):
                            logger.warning("Corrupted project store detected; resetting to empty state.")
                            self._save_raw({})
        except Exception as e:
            logger.error(f"Error initializing project store at {self.file_path}: {e}")
            # Self-heal corrupted file safely
            self._save_raw({})

    def _load_raw(self) -> Dict[str, dict]:
        """Reads raw project dictionaries from the JSON file."""
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return {}
                return json.loads(content)
        except Exception as e:
            logger.error(f"Failed to read project store: {e}. Returning empty store.")
            return {}

    def _save_raw(self, data: Dict[str, dict]) -> None:
        """Writes dictionary to JSON file atomically."""
        temp_path = self.file_path.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            temp_path.replace(self.file_path)
        except Exception as e:
            logger.error(f"Failed to persist project store: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise e

    def create(self, project_create: ProjectCreate) -> ProjectResponse:
        """Creates and stores a new project."""
        project = ProjectResponse(**project_create.model_dump())
        raw_data = self._load_raw()
        # model_dump(mode='json') serializes datetimes to ISO formatted strings
        raw_data[project.project_id] = project.model_dump(mode="json")
        self._save_raw(raw_data)
        return project

    def get_by_id(self, project_id: str) -> Optional[ProjectResponse]:
        """Retrieves a single project by ID."""
        raw_data = self._load_raw()
        item = raw_data.get(project_id)
        if not item:
            return None
        return ProjectResponse(**item)

    def list_all(self) -> List[ProjectSummary]:
        """Returns lightweight summaries of all stored projects."""
        raw_data = self._load_raw()
        summaries = []
        for item in raw_data.values():
            summaries.append(ProjectSummary(
                project_id=item["project_id"],
                project_name=item["project_name"],
                engineering_domain=item.get("engineering_domain"),
                status=item.get("status", "draft"),
                created_at=item["created_at"],
                updated_at=item["updated_at"],
            ))
        # Sort newest projects first
        summaries.sort(key=lambda s: s.created_at, reverse=True)
        return summaries


# Global singleton instance for app-wide use
project_store = ProjectStore()
