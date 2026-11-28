import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from app.api.analysis import (
    get_analysis_by_id,
    get_latest_project_analysis,
    list_project_analyses,
    run_project_analysis,
)
from app.models.analysis import (
    AnalysisRecord,
    AnalysisRequest,
    EngineeringAnalysis,
    SpecificationStatus,
)
from app.models.document import DocumentMetadata, ExtractionStatus
from app.models.project import ProjectCreate
from app.services.analysis_service import AnalysisService, AnalysisServiceError
from app.services.analysis_store import AnalysisStore
from app.services.document_parser import DocumentParser
from app.services.document_store import DocumentStore
from app.services.gemini_service import (
    GeminiConfigError,
    GeminiRateLimitError,
    GeminiService,
)
from app.services.project_store import ProjectStore
from fastapi import HTTPException


def get_sample_mock_analysis() -> dict:
    """Returns a valid dictionary payload adhering strictly to EngineeringAnalysis schema."""
    return {
        "executive_summary": "Comprehensive R&D analysis for an Autonomous Mobile Robot (AMR) high-payload steering actuator.",
        "engineering_requirements": [
            {
                "requirement_id": "REQ-01",
                "description": "Continuous torque of 45 Nm at 120 RPM.",
                "category": "Mechanical",
                "priority": "critical",
                "source_reference": "doc-amr-spec p.1",
                "verification_method": "Dynamometer bench testing",
            },
            {
                "requirement_id": "REQ-02",
                "description": "Ingress protection rating IP67.",
                "category": "Environmental",
                "priority": "high",
                "source_reference": None,
                "verification_method": "Submersion chamber test",
            },
        ],
        "existing_system_analysis": {
            "description": "Previous generation used open-loop stepper motors with belt transmission.",
            "identified_components": ["NEMA 34 Stepper", "Timing Belt GT3", "Open bearing block"],
            "current_capabilities": ["Max payload 250 kg", "Speed 0.8 m/s"],
            "limitations": ["Thermal throttling during continuous duty", "Belt slip under shock load"],
        },
        "gap_analysis": [
            {
                "gap": "Lack of absolute position feedback upon power-on.",
                "why_it_matters": "Requires homing sequence which delays operational startup.",
                "severity": "medium",
                "supporting_evidence": "doc-amr-spec p.2",
            }
        ],
        "subsystem_architecture": [
            {
                "subsystem_name": "Integrated Drive & Planetary Reducer",
                "purpose": "Provide primary traction and steering articulation.",
                "proposed_components": ["Frameless BLDC motor", "10:1 Planetary gearbox", "Magnetic absolute encoder"],
                "how_subsystems_interact": "CANopen bus interface to Main Flight Controller.",
                "technical_rationale": "Direct inline gearbox minimizes backlash and eliminates belt slip.",
            }
        ],
        "bill_of_materials": [
            {
                "component_name": "Frameless BLDC Stator/Rotor Pair",
                "description": "High torque density 48V brushless motor",
                "quantity": 2.0,
                "unit": "units",
                "technical_specifications": "48V DC, 45Nm peak, Class H insulation",
                "specification_status": "verified",
                "estimated_unit_cost": None,  # Explicitly unknown, not fabricated
                "estimated_total_cost": None,
                "currency": "USD",
                "cost_basis": "Unquoted - requires custom winding supplier quote",
                "notes": "Verify thermal dissipation via motor casing",
            },
            {
                "component_name": "Precision Planetary Gearbox",
                "description": "Inline 10:1 gear reducer",
                "quantity": 2.0,
                "unit": "units",
                "technical_specifications": "Backlash < 3 arcmin, 120Nm rated output",
                "specification_status": "inferred",
                "estimated_unit_cost": 350.0,
                "estimated_total_cost": 700.0,
                "currency": "USD",
                "cost_basis": "Catalog benchmark estimate from comparable units",
                "notes": "Standard industrial stock component",
            },
        ],
        "cost_analysis": {
            "estimated_total_cost": 700.0,
            "currency": "USD",
            "cost_breakdown": {"Gearbox": 700.0},
            "estimation_methodology": "Partial preliminary benchmark. Key custom motor windings lack quoted supplier prices.",
            "confidence_level": "low",
            "missing_pricing_information": ["Frameless BLDC custom motor", "Custom CNC aluminum hub casting"],
        },
        "risk_analysis": [
            {
                "risk_description": "Thermal saturation inside sealed IP67 hub housing.",
                "category": "Technical",
                "likelihood": "high",
                "impact": "high",
                "severity": "high",
                "mitigation_strategy": "Incorporate conductive thermal potting compound and external radial cooling fins.",
            }
        ],
        "feasibility_analysis": {
            "technical_feasibility": "High: Planetary BLDC drives are standard high-reliability robotics architectures.",
            "manufacturing_feasibility": "Medium: Custom motor housings require 5-axis CNC machining.",
            "operational_feasibility": "High: Sealed IP67 envelope protects against warehouse debris.",
            "key_limitations": ["Requires 48V power supply", "Thermal duty cycle limited to 80% at max torque"],
        },
        "assumptions_and_evidence": {
            "assumptions_made": ["Ambient warehouse temperature does not exceed 40C."],
            "verified_facts": ["AMR requires 45Nm torque as stated in doc-amr-spec p.1."],
            "ai_generated_inferences": ["A 10:1 planetary reduction ratio aligns motor base speed with wheel RPM."],
            "missing_information": ["Exact battery discharge curve and peak bus voltage ripple."],
            "source_document_ids": ["doc-amr-spec"],
            "source_page_references": ["doc-amr-spec p.1", "doc-amr-spec p.2"],
        },
        "calculations_requiring_verification": [
            "FEA stress analysis on wheel shaft under dynamic 500kg side shock loads.",
            "CFD / thermal steady-state dissipation model for sealed housing.",
        ],
    }


class TestEngineeringAnalysisPipeline(unittest.TestCase):
    def setUp(self):
        self.test_dir = tempfile.mkdtemp()
        self.projects_file = Path(self.test_dir) / "projects.json"
        self.doc_uploads = Path(self.test_dir) / "uploads"
        self.doc_metadata = Path(self.test_dir) / "documents.json"
        self.doc_extracted = Path(self.test_dir) / "extracted"
        self.analyses_dir = Path(self.test_dir) / "analyses"

        self.project_store = ProjectStore(file_path=self.projects_file)
        self.doc_store = DocumentStore(
            uploads_dir=self.doc_uploads,
            metadata_file=self.doc_metadata,
            extracted_dir=self.doc_extracted,
        )
        self.analysis_store = AnalysisStore(base_dir=self.analyses_dir)

        # Create project 1
        self.project1 = self.project_store.create(ProjectCreate(
            project_name="Autonomous Mobile Robot Steer Drive",
            engineering_domain="Robotics & Controls",
            engineering_brief="Design a high-torque steering hub with IP67 sealing for warehouse robots.",
        ))

        # Create project 2 (for cross-project checks)
        self.project2 = self.project_store.create(ProjectCreate(
            project_name="Hydraulic Valve Project",
        ))

        # Upload a document to project 1
        spec_text = b"AMR Steer Drive Specification:\nTorque requirement: 45 Nm continuous at 120 RPM.\nOperating voltage: 48V."
        dest, stored_fn = self.doc_store.save_upload_file(spec_text, "amr_spec.txt")
        self.doc1_meta = DocumentMetadata(
            project_id=self.project1.project_id,
            filename="amr_spec.txt",
            stored_filename=stored_fn,
            file_type="txt",
            file_size=len(spec_text),
            extraction_status=ExtractionStatus.SUCCESS,
            page_count=1,
            extracted_text_length=len(spec_text),
        )
        parse_res = DocumentParser.parse_txt(spec_text)
        self.doc_store.save_extracted_content(self.doc1_meta.document_id, parse_res.pages, parse_res.sections)
        self.doc1 = self.doc_store.record_document(self.doc1_meta, sections_count=len(parse_res.sections))

        # Upload a document to project 2
        p2_text = b"Hydraulic flow: 50 L/min."
        _, p2_fn = self.doc_store.save_upload_file(p2_text, "hydraulic.txt")
        self.doc2_meta = DocumentMetadata(
            project_id=self.project2.project_id,
            filename="hydraulic.txt",
            stored_filename=p2_fn,
            file_type="txt",
            file_size=len(p2_text),
        )
        self.doc2 = self.doc_store.record_document(self.doc2_meta)

        self.service = AnalysisService()

    def tearDown(self):
        shutil.rmtree(self.test_dir, ignore_errors=True)

    @patch("app.services.analysis_service.gemini_service")
    @patch("app.services.analysis_service.project_store")
    @patch("app.services.analysis_service.document_store")
    @patch("app.services.analysis_service.analysis_store")
    def test_valid_complete_analysis_single_gemini_call(
        self, mock_astil, mock_docstore, mock_projstore, mock_gemini
    ):
        """Verify successful end-to-end analysis triggers exactly ONE Gemini call."""
        mock_projstore.get_by_id.return_value = self.project1
        mock_docstore.get_document_metadata.return_value = self.doc1
        mock_docstore.get_document_detail.return_value = self.doc_store.get_document_detail(self.doc1.document_id)

        sample_dict = get_sample_mock_analysis()
        validated_analysis = EngineeringAnalysis.model_validate(sample_dict)
        mock_gemini.generate_structured.return_value = validated_analysis

        service = AnalysisService()
        record = service.run_analysis(
            project_id=self.project1.project_id,
            engineering_brief="Refined brief for high shock load applications.",
            document_ids=[self.doc1.document_id],
        )

        # Verify exactly ONE call to Gemini
        self.assertEqual(mock_gemini.generate_structured.call_count, 1)

        # Verify returned data integrity
        self.assertEqual(record.project_id, self.project1.project_id)
        self.assertEqual(record.status, "completed")
        self.assertIn(self.doc1.document_id, record.document_ids_used)
        self.assertEqual(len(record.analysis.engineering_requirements), 2)
        self.assertEqual(record.analysis.engineering_requirements[0].priority, "critical")

        # Verify unverified prices remain None
        bom_motor = next(b for b in record.analysis.bill_of_materials if "BLDC" in b.component_name)
        self.assertIsNone(bom_motor.estimated_unit_cost)
        self.assertEqual(bom_motor.specification_status, SpecificationStatus.VERIFIED)

        # Verify store persistence was called
        mock_astil.save_analysis.assert_called_once()

    def test_missing_project_error(self):
        """Verify AnalysisServiceError 404 when project does not exist."""
        with patch("app.services.analysis_service.project_store", self.project_store):
            with self.assertRaises(AnalysisServiceError) as cm:
                self.service.run_analysis(project_id="non-existent-proj")
            self.assertEqual(cm.exception.status_code, 404)

    def test_invalid_document_id_error(self):
        """Verify AnalysisServiceError 404 when a document ID is invalid."""
        with patch("app.services.analysis_service.project_store", self.project_store), \
             patch("app.services.analysis_service.document_store", self.doc_store):
            with self.assertRaises(AnalysisServiceError) as cm:
                self.service.run_analysis(
                    project_id=self.project1.project_id,
                    document_ids=["fake-doc-uuid"],
                )
            self.assertEqual(cm.exception.status_code, 404)

    def test_document_cross_project_ownership_error(self):
        """Verify AnalysisServiceError 400 when document belongs to another project."""
        with patch("app.services.analysis_service.project_store", self.project_store), \
             patch("app.services.analysis_service.document_store", self.doc_store):
            with self.assertRaises(AnalysisServiceError) as cm:
                self.service.run_analysis(
                    project_id=self.project1.project_id,
                    document_ids=[self.doc2.document_id],  # Belongs to project 2!
                )
            self.assertEqual(cm.exception.status_code, 400)
            self.assertIn("does not belong to project", cm.exception.message)

    def test_missing_brief_and_documents_error(self):
        """Verify AnalysisServiceError 400 when neither brief nor docs are available."""
        empty_proj = self.project_store.create(ProjectCreate(project_name="Empty Project"))
        with patch("app.services.analysis_service.project_store", self.project_store), \
             patch("app.services.analysis_service.document_store", self.doc_store):
            with self.assertRaises(AnalysisServiceError) as cm:
                self.service.run_analysis(
                    project_id=empty_proj.project_id,
                    engineering_brief="",
                    document_ids=[],
                )
            self.assertEqual(cm.exception.status_code, 400)
            self.assertIn("No engineering brief", cm.exception.message)

    def test_analysis_store_crud_and_latest(self):
        """Verify saving, retrieving by ID, listing, and fetching latest analysis."""
        sample_dict = get_sample_mock_analysis()
        analysis_data = EngineeringAnalysis.model_validate(sample_dict)

        rec1 = AnalysisRecord(
            project_id=self.project1.project_id,
            status="completed",
            analysis=analysis_data,
        )
        self.analysis_store.save_analysis(rec1)

        # Retrieve by ID
        fetched = self.analysis_store.get_by_id(rec1.analysis_id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.analysis_id, rec1.analysis_id)
        self.assertEqual(len(fetched.analysis.bill_of_materials), 2)

        # Create a second analysis to verify latest ordering
        rec2 = AnalysisRecord(
            project_id=self.project1.project_id,
            status="completed",
            analysis=analysis_data,
        )
        self.analysis_store.save_analysis(rec2)

        summaries = self.analysis_store.list_by_project(self.project1.project_id)
        self.assertEqual(len(summaries), 2)

        latest = self.analysis_store.get_latest_by_project(self.project1.project_id)
        self.assertIsNotNone(latest)
        self.assertEqual(latest.analysis_id, rec2.analysis_id)

    @patch("app.api.analysis.analysis_service")
    def test_api_gemini_error_translations(self, mock_service):
        """Verify API routes map GeminiServiceErrors to appropriate HTTP status codes."""
        # Config error -> 503
        mock_service.run_analysis.side_effect = GeminiConfigError("Missing key")
        with self.assertRaises(HTTPException) as cm:
            run_project_analysis("p1", AnalysisRequest())
        self.assertEqual(cm.exception.status_code, 503)

        # Rate limit -> 429
        mock_service.run_analysis.side_effect = GeminiRateLimitError("Quota limit")
        with self.assertRaises(HTTPException) as cm:
            run_project_analysis("p1", AnalysisRequest())
        self.assertEqual(cm.exception.status_code, 429)


if __name__ == "__main__":
    unittest.main()
