"""Data models for incident investigation."""

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    """Log severity levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    NOTICE = "NOTICE"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    ALERT = "ALERT"
    EMERGENCY = "EMERGENCY"


class LogEntry(BaseModel):
    """Represents a single log entry from Cloud Logging."""

    project: str
    timestamp: datetime
    severity: str
    resource: str
    labels: dict[str, str] = Field(default_factory=dict)
    payload: Any
    trace_id: Optional[str] = None
    span_id: Optional[str] = None
    insert_id: Optional[str] = None

    class Config:
        frozen = True


class ParsedQuery(BaseModel):
    """Parsed incident query with extracted parameters."""

    original_query: str
    filter_expression: str
    start_time: datetime
    end_time: datetime
    services: list[str] = Field(default_factory=list)
    severity_filter: Optional[str] = None
    keywords: list[str] = Field(default_factory=list)


class LogCorrelation(BaseModel):
    """Represents a correlation between log entries."""

    correlation_id: str
    correlation_type: str  # trace, temporal, causal, pattern
    entries: list[LogEntry]
    confidence: float = Field(ge=0.0, le=1.0)
    description: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class TimelineEvent(BaseModel):
    """A single event in the incident timeline."""

    timestamp: datetime
    event_type: str
    description: str
    severity: str
    source: str
    related_entries: list[str] = Field(default_factory=list)  # Entry IDs
    is_root_cause: bool = False


class RootCauseAnalysis(BaseModel):
    """Root cause analysis results from Gemini."""

    cause: str
    confidence: str  # high, medium, low
    evidence: list[str]
    contributing_factors: list[str]
    impact: str
    raw_analysis: str
    analyzed_at: datetime = Field(default_factory=datetime.utcnow)


class Incident(BaseModel):
    """Historical incident record."""

    incident_id: str
    title: str
    description: str
    root_cause: str
    resolution: str
    services_affected: list[str]
    started_at: datetime
    resolved_at: Optional[datetime] = None
    severity: str
    tags: list[str] = Field(default_factory=list)


class RemediationStep(BaseModel):
    """A single remediation step."""

    priority: str  # P0, P1, P2
    action: str
    description: str
    estimated_time: str
    owner: Optional[str] = None
    automated: bool = False


class InvestigationResult(BaseModel):
    """Complete results from an incident investigation."""

    query: str
    logs: list[LogEntry]
    correlations: list[dict[str, Any]]
    timeline: list[TimelineEvent]
    root_cause: RootCauseAnalysis
    similar_incidents: list[Incident]
    remediation_steps: list[str]
    investigated_at: datetime

    @property
    def summary(self) -> str:
        """Generate a brief summary of the investigation."""
        return (
            f"Investigation found {len(self.logs)} relevant log entries "
            f"with {len(self.correlations)} correlations. "
            f"Root cause ({self.root_cause.confidence} confidence): {self.root_cause.cause}"
        )


class IncidentReport(BaseModel):
    """Generated incident report."""

    incident_id: str
    title: str
    format: str  # markdown, pdf, html
    content: str
    executive_summary: str
    technical_details: str
    timeline_section: str
    remediation_section: str
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    investigation_result: Optional[InvestigationResult] = None

    def save(self, path: str) -> None:
        """Save the report to a file."""
        with open(path, "w") as f:
            f.write(self.content)
