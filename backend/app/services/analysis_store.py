import json
import logging
from pathlib import Path
from typing import List, Optional

from app.config import settings
from app.models.analysis import AnalysisRecord, AnalysisSummary

logger = logging.getLogger(__name__)


class AnalysisStore:
    """Thread-safe, atomic JSON storage for project analyses.
    
    Stores individual analyses under backend/data/analyses/{analysis_id}.json
    and maintains an index in backend/data/analyses/analyses_index.json.
    """

    def __init__(self, base_dir: Optional[Path] = None):
        self.base_dir = base_dir or (settings.DATA_DIR / "analyses")
        self.index_file = self.base_dir / "analyses_index.json"
        self._ensure_storage_ready()

    def _ensure_storage_ready(self) -> None:
        try:
            self.base_dir.mkdir(parents=True, exist_ok=True)
            if not self.index_file.exists():
                self._save_index({})
            else:
                with open(self.index_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if not content:
                        self._save_index({})
                    else:
                        data = json.loads(content)
                        if not isinstance(data, dict):
                            self._save_index({})
        except Exception as e:
            logger.error(f"Error initializing AnalysisStore: {e}")
            self._save_index({})

    def _load_index(self) -> dict:
        try:
            with open(self.index_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    return {}
                return json.loads(content)
        except Exception as e:
            logger.error(f"Failed to read analysis index: {e}")
            return {}

    def _save_index(self, data: dict) -> None:
        temp_path = self.index_file.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, default=str)
            temp_path.replace(self.index_file)
        except Exception as e:
            logger.error(f"Failed to save analysis index: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise e

    def save_analysis(self, record: AnalysisRecord) -> AnalysisRecord:
        """Atomically saves the analysis payload and updates the project index."""
        record_file = self.base_dir / f"{record.analysis_id}.json"
        temp_path = record_file.with_suffix(".tmp")
        try:
            with open(temp_path, "w", encoding="utf-8") as f:
                # Use model_dump with mode='json' for clean datetime & enum serialization
                json.dump(record.model_dump(mode="json"), f, indent=2)
            temp_path.replace(record_file)
        except Exception as e:
            logger.error(f"Failed to write analysis record {record.analysis_id}: {e}")
            if temp_path.exists():
                temp_path.unlink()
            raise e

        # Update index
        index = self._load_index()
        summary = {
            "analysis_id": record.analysis_id,
            "project_id": record.project_id,
            "status": record.status,
            "created_at": record.created_at.isoformat(),
            "executive_summary": record.analysis.executive_summary[:200] + "...",
            "requirements_count": len(record.analysis.engineering_requirements),
            "bom_items_count": len(record.analysis.bill_of_materials),
            "risks_count": len(record.analysis.risk_analysis),
        }
        index[record.analysis_id] = summary
        self._save_index(index)
        return record

    def get_by_id(self, analysis_id: str) -> Optional[AnalysisRecord]:
        """Loads full analysis record from its JSON file."""
        record_file = self.base_dir / f"{analysis_id}.json"
        if not record_file.exists():
            return None
        try:
            with open(record_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return AnalysisRecord.model_validate(data)
        except Exception as e:
            logger.error(f"Failed to read analysis record {analysis_id}: {e}")
            return None

    def list_by_project(self, project_id: str) -> List[AnalysisSummary]:
        """Lists all analysis summaries for a given project (newest first)."""
        index = self._load_index()
        summaries: List[AnalysisSummary] = []
        for item in index.values():
            if item.get("project_id") == project_id:
                summaries.append(AnalysisSummary.model_validate(item))
        summaries.sort(key=lambda s: s.created_at, reverse=True)
        return summaries

    def get_latest_by_project(self, project_id: str) -> Optional[AnalysisRecord]:
        """Retrieves the newest full analysis record for a given project."""
        summaries = self.list_by_project(project_id)
        if not summaries:
            return None
        latest_summary = summaries[0]
        return self.get_by_id(latest_summary.analysis_id)


# Global analysis store instance
analysis_store = AnalysisStore()
