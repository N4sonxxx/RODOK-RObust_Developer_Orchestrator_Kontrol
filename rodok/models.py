from dataclasses import dataclass, field
from typing import List

@dataclass
class ReportTask:
    id: int
    priority: str
    title: str
    description: str
    files: List[str] = field(default_factory=list)
    implementation_steps: List[str] = field(default_factory=list)
    expected_impact: str = ""
    effort: str = ""
    raw_section: str = ""

@dataclass
class FixPlan:
    task_id: int
    summary: str
    risk_level: str
    files_to_modify: List[str]
    files_to_create: List[str] = field(default_factory=list)
    validation_commands: List[str] = field(default_factory=list)
    implementation_notes: List[str] = field(default_factory=list)
    patch: str = ""

@dataclass
class PatchReviewResult:
    approved: bool
    risk_level: str
    issues: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)

@dataclass
class RodokConfig:
    ai_provider: str = "nvidia"
    api_key: str = ""
    base_url: str = "https://integrate.api.nvidia.com/v1"
    model: str = ""
    max_context_chars: int = 120000
