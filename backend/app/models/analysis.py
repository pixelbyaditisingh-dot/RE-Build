from datetime import datetime, timezone
from typing import Dict, List, Optional
from enum import Enum
from uuid import uuid4
from pydantic import BaseModel, ConfigDict, Field


def generate_uuid() -> str:
    return str(uuid4())


def get_current_utc() -> datetime:
    return datetime.now(timezone.utc)


class SpecificationStatus(str, Enum):
    VERIFIED = "verified"
    INFERRED = "inferred"
    ASSUMED = "assumed"
    ESTIMATED = "estimated"


class RequirementPriority(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class SeverityLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class LikelihoodLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ConfidenceLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


# ---------------------------------------------------------
# A. Engineering Requirements
# ---------------------------------------------------------
class EngineeringRequirement(BaseModel):
    requirement_id: str = Field(..., description="Unique code e.g. REQ-01")
    description: str = Field(..., description="Technical requirement detail")
    category: str = Field(..., description="e.g. Functional, Operational, Mechanical, Thermal, Regulatory")
    priority: RequirementPriority = Field(default=RequirementPriority.MEDIUM)
    source_reference: Optional[str] = Field(default=None, description="Document ID and/or page number if verified")
    verification_method: str = Field(default="Inspection", description="Test, Analysis, Inspection, Demonstration")


# ---------------------------------------------------------
# B. Existing System Analysis
# ---------------------------------------------------------
class ExistingSystemAnalysis(BaseModel):
    description: Optional[str] = Field(default=None, description="Overview of the baseline or existing system")
    identified_components: List[str] = Field(default_factory=list, description="Known existing parts or subassemblies")
    current_capabilities: List[str] = Field(default_factory=list, description="Verified operating capacities")
    limitations: List[str] = Field(default_factory=list, description="Known operational bottlenecks or failure modes")


# ---------------------------------------------------------
# C. Gap Analysis
# ---------------------------------------------------------
class GapItem(BaseModel):
    gap: str = Field(..., description="Description of the technical or performance deficit")
    why_it_matters: str = Field(..., description="Impact on system performance, reliability, or safety")
    severity: SeverityLevel = Field(default=SeverityLevel.MEDIUM)
    supporting_evidence: Optional[str] = Field(default=None, description="Source citation or lack thereof")


# ---------------------------------------------------------
# D. Proposed Subsystem Architecture
# ---------------------------------------------------------
class ProposedSubsystem(BaseModel):
    subsystem_name: str = Field(..., description="Name of subsystem e.g. Power Train, Chassis")
    purpose: str = Field(..., description="Primary engineering role and function")
    proposed_components: List[str] = Field(default_factory=list, description="Recommended parts/modules")
    how_subsystems_interact: str = Field(..., description="Mechanical, electrical, or data interfaces")
    technical_rationale: str = Field(..., description="Why this architecture was selected")


# ---------------------------------------------------------
# E. Bill of Materials (BOM)
# ---------------------------------------------------------
class BOMComponent(BaseModel):
    component_name: str = Field(..., description="Descriptive component title")
    description: str = Field(..., description="Function and mechanical application")
    quantity: float = Field(default=1.0, ge=0)
    unit: str = Field(default="units", description="units, kg, meters, liters, etc.")
    technical_specifications: str = Field(..., description="Dimensions, materials, tolerances, power ratings")
    specification_status: SpecificationStatus = Field(
        default=SpecificationStatus.INFERRED,
        description="verified (from source), inferred (derived), assumed (preliminary), or estimated"
    )
    estimated_unit_cost: Optional[float] = Field(default=None, ge=0, description="Null if unknown/unverified")
    estimated_total_cost: Optional[float] = Field(default=None, ge=0, description="Null if unknown/unverified")
    currency: str = Field(default="USD")
    cost_basis: Optional[str] = Field(default=None, description="Source of price estimate or 'Unknown'")
    notes: Optional[str] = Field(default=None)


# ---------------------------------------------------------
# F. Cost Analysis
# ---------------------------------------------------------
class CostBreakdownItem(BaseModel):
    category: str = Field(..., description="Cost category")
    amount: Optional[float] = Field(default=None, ge=0)
class CostAnalysis(BaseModel):
    estimated_total_cost: Optional[float] = Field(default=None, ge=0, description="Null if prices are unavailable")
    currency: str = Field(default="USD")
    cost_breakdown: Dict[str, float] = Field(default_factory=dict, description="Category-wise cost breakdown")
    estimation_methodology: str = Field(..., description="How costs were calculated or why pricing is absent")
    confidence_level: ConfidenceLevel = Field(default=ConfidenceLevel.LOW)
    missing_pricing_information: List[str] = Field(
        default_factory=list,
        description="Components or materials lacking verified price data"
    )


# ---------------------------------------------------------
# G. Risk Analysis
# ---------------------------------------------------------
class RiskItem(BaseModel):
    risk_description: str = Field(..., description="Potential technical failure mode or hazard")
    category: str = Field(default="Technical", description="Technical, Manufacturing, Operational, Safety, Supply")
    likelihood: LikelihoodLevel = Field(default=LikelihoodLevel.MEDIUM)
    impact: SeverityLevel = Field(default=SeverityLevel.MEDIUM)
    severity: SeverityLevel = Field(default=SeverityLevel.MEDIUM)
    mitigation_strategy: str = Field(..., description="Actionable engineering mitigation")


# ---------------------------------------------------------
# H. Feasibility Analysis
# ---------------------------------------------------------
class FeasibilityAnalysis(BaseModel):
    technical_feasibility: str = Field(..., description="Assessment of physics, materials, and technology readiness")
    manufacturing_feasibility: str = Field(..., description="Tooling, fabrication processes, tolerance achievability")
    operational_feasibility: str = Field(..., description="Deployment, maintenance, and duty cycle viability")
    key_limitations: List[str] = Field(default_factory=list, description="Primary roadblocks or constraints")


# ---------------------------------------------------------
# I. Assumptions and Evidence
# ---------------------------------------------------------
class AssumptionsAndEvidence(BaseModel):
    assumptions_made: List[str] = Field(default_factory=list, description="Unverified technical assumptions")
    verified_facts: List[str] = Field(default_factory=list, description="Facts with direct citation in uploaded documents")
    ai_generated_inferences: List[str] = Field(default_factory=list, description="Engineering deductions made by AI")
    missing_information: List[str] = Field(default_factory=list, description="Critical specs or constraints absent from brief")
    source_document_ids: List[str] = Field(default_factory=list, description="IDs of documents utilized")
    source_page_references: List[str] = Field(default_factory=list, description="Page references cited e.g. doc-1 p.2")


# ---------------------------------------------------------
# J. Top-Level Unified Engineering Analysis Model
# ---------------------------------------------------------
class EngineeringAnalysis(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    executive_summary: str = Field(..., description="High-level engineering overview of the project and findings")
    engineering_requirements: List[EngineeringRequirement] = Field(default_factory=list)
    existing_system_analysis: ExistingSystemAnalysis = Field(default_factory=ExistingSystemAnalysis)
    gap_analysis: List[GapItem] = Field(default_factory=list)
    subsystem_architecture: List[ProposedSubsystem] = Field(default_factory=list)
    bill_of_materials: List[BOMComponent] = Field(default_factory=list)
    cost_analysis: CostAnalysis
    risk_analysis: List[RiskItem] = Field(default_factory=list)
    feasibility_analysis: FeasibilityAnalysis
    assumptions_and_evidence: AssumptionsAndEvidence
    calculations_requiring_verification: List[str] = Field(
        default_factory=list,
        description="Formal calculations (FEA, CFD, stress, thermal) requiring human PE sign-off"
    )


# ---------------------------------------------------------
# Request & Response API DTOs
# ---------------------------------------------------------
class AnalysisRequest(BaseModel):
    engineering_brief: Optional[str] = Field(
        default=None,
        description="Additional or overriding engineering brief for this analysis run"
    )
    document_ids: List[str] = Field(
        default_factory=list,
        description="List of uploaded document IDs to include in the context"
    )


class AnalysisRecord(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    analysis_id: str = Field(default_factory=generate_uuid)
    project_id: str = Field(...)
    status: str = Field(default="completed", description="completed, failed")
    created_at: datetime = Field(default_factory=get_current_utc)
    document_ids_used: List[str] = Field(default_factory=list)
    is_context_truncated: bool = Field(default=False)
    analysis: EngineeringAnalysis


class AnalysisSummary(BaseModel):
    analysis_id: str
    project_id: str
    status: str
    created_at: datetime
    executive_summary: str
    requirements_count: int
    bom_items_count: int
    risks_count: int
