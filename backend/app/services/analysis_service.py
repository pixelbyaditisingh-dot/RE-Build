import logging
from typing import List, Optional, Tuple

from app.models.analysis import (
    AnalysisRecord,
    EngineeringAnalysis,
)
from app.services.analysis_store import analysis_store
from app.services.document_store import document_store
from app.services.gemini_service import gemini_service
from app.services.project_store import project_store

logger = logging.getLogger(__name__)

# Token/Context limits: 24,000 characters (~6,000 tokens) keeps single-request fast and well within limits
DEFAULT_MAX_CONTEXT_CHARS = 24000


class AnalysisServiceError(Exception):
    """Domain exception for analysis failures."""
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class AnalysisService:
    """Orchestrates comprehensive engineering R&D analysis via exactly ONE Gemini API call."""

    def __init__(self, max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS):
        self.max_context_chars = max_context_chars

    def run_analysis(
        self,
        project_id: str,
        engineering_brief: Optional[str] = None,
        document_ids: Optional[List[str]] = None,
        mock_data: Optional[dict] = None,
    ) -> AnalysisRecord:
        """Executes full analysis workflow for a project in a single Gemini request.
        
        Steps:
        1. Validates project existence.
        2. Validates document existence and project association.
        3. Extracts document text with citations, respecting context size.
        4. Constructs grounded prompt with explicit engineering instructions.
        5. Calls gemini_service.generate_structured() exactly once.
        6. Persists AnalysisRecord and returns it.
        """
        # 1. Verify project exists
        project = project_store.get_by_id(project_id)
        if not project:
            raise AnalysisServiceError(f"Project with ID '{project_id}' not found.", status_code=404)

        # Determine effective brief
        effective_brief = (engineering_brief or "").strip()
        if not effective_brief:
            effective_brief = (project.engineering_brief or "").strip()

        # 2. Verify selected documents
        doc_ids = document_ids or []
        docs_context, is_truncated, valid_doc_ids = self._assemble_document_context(project_id, doc_ids)

        # 3. Check for usable engineering context
        if not effective_brief and not docs_context:
            raise AnalysisServiceError(
                "Cannot perform analysis: No engineering brief or readable document text provided.",
                status_code=400,
            )

        # 4. Construct single unified prompt
        prompt = self._build_unified_prompt(
            project_name=project.project_name,
            engineering_domain=project.engineering_domain or "Industrial Engineering",
            brief=effective_brief,
            docs_context=docs_context,
            is_truncated=is_truncated,
            doc_ids=valid_doc_ids,
        )

        # 5. Call Gemini service exactly once
        analysis_result = gemini_service.generate_structured(
            prompt=prompt,
            response_model=EngineeringAnalysis,
            mock_data=mock_data,
        )

        # 6. Record and persist
        record = AnalysisRecord(
            project_id=project_id,
            status="completed",
            document_ids_used=valid_doc_ids,
            is_context_truncated=is_truncated,
            analysis=analysis_result,
        )

        analysis_store.save_analysis(record)
        return record

    def _assemble_document_context(
        self, project_id: str, doc_ids: List[str]
    ) -> Tuple[str, bool, List[str]]:
        """Assembles extracted text with citations and enforces character limits."""
        context_parts: List[str] = []
        total_chars = 0
        is_truncated = False
        valid_doc_ids: List[str] = []

        for doc_id in doc_ids:
            doc_meta = document_store.get_document_metadata(doc_id)
            if not doc_meta:
                raise AnalysisServiceError(
                    f"Document with ID '{doc_id}' not found.", status_code=404
                )
            if doc_meta.project_id != project_id:
                raise AnalysisServiceError(
                    f"Document '{doc_id}' ({doc_meta.filename}) does not belong to project '{project_id}'.",
                    status_code=400,
                )

            valid_doc_ids.append(doc_id)
            doc_detail = document_store.get_document_detail(doc_id)
            if not doc_detail or not doc_detail.pages:
                continue

            for page in doc_detail.pages:
                if not page.has_text:
                    continue
                header = f"\n[DOCUMENT: {doc_meta.filename} (ID: {doc_id}) | PAGE {page.page_number}]\n"
                page_content = header + page.text.strip()
                page_len = len(page_content)

                if total_chars + page_len > self.max_context_chars:
                    # Append partial text up to limit
                    remaining = self.max_context_chars - total_chars
                    if remaining > 100:
                        context_parts.append(page_content[:remaining] + "\n...[CONTEXT TRUNCATED DUE TO SIZE LIMIT]...")
                    is_truncated = True
                    break
                else:
                    context_parts.append(page_content)
                    total_chars += page_len

            if is_truncated:
                break

        return "\n".join(context_parts), is_truncated, valid_doc_ids

    def _build_unified_prompt(
        self,
        project_name: str,
        engineering_domain: str,
        brief: str,
        docs_context: str,
        is_truncated: bool,
        doc_ids: List[str],
    ) -> str:
        """Constructs an exhaustive engineering prompt strictly enforcing grounding and uncertainty."""
        truncation_note = (
            "\n[NOTE: Source document context was truncated to respect token bounds. Do not claim unreviewed pages were analyzed.]\n"
            if is_truncated
            else ""
        )

        return f"""Perform an end-to-end industrial engineering analysis for the following project.

PROJECT OVERVIEW:
- Project Name: {project_name}
- Domain: {engineering_domain}
- Included Document IDs: {", ".join(doc_ids) if doc_ids else "None"}

ENGINEERING BRIEF:
{brief if brief else "No manual brief provided. Infer objectives from attached documentation."}

EXTRACTED DOCUMENT CONTEXT WITH CITATIONS:
{docs_context if docs_context else "No document text available. Base analysis solely on the brief."}
{truncation_note}

MANDATORY EVIDENCE INTEGRITY RULES:
1. Grounding & Statuses: For each BOM item, requirement, and gap, specify whether it is:
   - "verified": directly corroborated by quotes/data in the provided documents with page references.
   - "inferred": logical engineering conclusion derived from facts.
   - "assumed": unstated baseline assumption made for preliminary design.
   - "estimated": preliminary calculation or metric.
2. Pricing Honesty: If component market prices or raw material costs are not explicitly known or supported by an objective basis, set `estimated_unit_cost` and `estimated_total_cost` to null. Do NOT invent prices. Populate `missing_pricing_information` with items that need supplier quotes.
3. Zero Hallucinated Citations: Only cite document IDs and page numbers that actually appear above.
4. Feasibility & Safety: Do NOT state that a system is certified, validated, or safe without empirical proof. List specific engineering calculations (FEA, CFD, thermal, fatigue) that require licensed Professional Engineer sign-off in `calculations_requiring_verification`.
5. Return a complete JSON object adhering strictly to the EngineeringAnalysis schema.
"""


# Global analysis service instance
analysis_service = AnalysisService()
