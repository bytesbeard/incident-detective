"""Core IncidentDetective class - main entry point for incident investigation."""

from datetime import datetime, timedelta
from typing import Optional

from google.adk import Agent
from google.cloud import logging as cloud_logging
import vertexai
from vertexai.generative_models import GenerativeModel

from incident_detective.core.models import (
    Incident,
    IncidentReport,
    InvestigationResult,
    LogEntry,
    RootCauseAnalysis,
)
from incident_detective.correlation.engine import CorrelationEngine
from incident_detective.query.builder import DynamicQueryBuilder
from incident_detective.reports.generator import ReportGenerator


class IncidentDetective:
    """Autonomous incident investigation agent using Google ADK and Gemini."""

    def __init__(
        self,
        projects: list[str],
        vertex_project: Optional[str] = None,
        vertex_location: str = "us-central1",
        model_name: str = "gemini-1.5-pro",
    ):
        """Initialize the Incident Detective.

        Args:
            projects: List of GCP project IDs to investigate across.
            vertex_project: Project for Vertex AI (defaults to first project).
            vertex_location: Vertex AI location.
            model_name: Gemini model to use for analysis.
        """
        self.projects = projects
        self.vertex_project = vertex_project or projects[0]
        self.vertex_location = vertex_location
        self.model_name = model_name

        # Initialize components
        self._init_clients()
        self.query_builder = DynamicQueryBuilder(self.gemini_model)
        self.correlation_engine = CorrelationEngine()
        self.report_generator = ReportGenerator()

        # Initialize the ADK agent
        self.agent = self._create_agent()

    def _init_clients(self) -> None:
        """Initialize Google Cloud clients."""
        # Initialize Cloud Logging clients for each project
        self.logging_clients = {
            project: cloud_logging.Client(project=project) for project in self.projects
        }

        # Initialize Vertex AI
        vertexai.init(project=self.vertex_project, location=self.vertex_location)
        self.gemini_model = GenerativeModel(self.model_name)

    def _create_agent(self) -> Agent:
        """Create the Google ADK agent with investigation tools."""
        agent = Agent(
            name="incident-detective",
            description="Autonomous incident investigation agent",
            model=self.model_name,
        )

        # Register investigation tools
        agent.register_tool(self.fetch_logs)
        agent.register_tool(self.correlate_events)
        agent.register_tool(self.analyze_root_cause)
        agent.register_tool(self.find_similar_incidents)
        agent.register_tool(self.generate_remediation_steps)

        return agent

    async def investigate(self, query: str) -> InvestigationResult:
        """Investigate an incident based on natural language query.

        Args:
            query: Natural language description of the incident.

        Returns:
            InvestigationResult with findings and recommendations.
        """
        # Parse the query to extract time window and filters
        parsed_query = await self.query_builder.parse_incident_query(query)

        # Fetch logs from all relevant projects
        all_logs: list[LogEntry] = []
        for project in self.projects:
            logs = await self.fetch_logs(
                project=project,
                filter_expr=parsed_query.filter_expression,
                start_time=parsed_query.start_time,
                end_time=parsed_query.end_time,
            )
            all_logs.extend(logs)

        # Correlate events across services
        correlations = await self.correlation_engine.correlate(all_logs)

        # Build incident timeline
        timeline = self.correlation_engine.build_timeline(all_logs, correlations)

        # Perform root cause analysis
        root_cause = await self.analyze_root_cause(all_logs, correlations, query)

        # Find similar historical incidents
        similar = await self.find_similar_incidents(root_cause)

        # Generate remediation steps
        remediation = await self.generate_remediation_steps(root_cause, similar)

        return InvestigationResult(
            query=query,
            logs=all_logs,
            correlations=correlations,
            timeline=timeline,
            root_cause=root_cause,
            similar_incidents=similar,
            remediation_steps=remediation,
            investigated_at=datetime.utcnow(),
        )

    async def fetch_logs(
        self,
        project: str,
        filter_expr: str,
        start_time: datetime,
        end_time: Optional[datetime] = None,
        max_entries: int = 1000,
    ) -> list[LogEntry]:
        """Fetch logs from Cloud Logging.

        Args:
            project: GCP project ID.
            filter_expr: Cloud Logging filter expression.
            start_time: Start of time window.
            end_time: End of time window (defaults to now).
            max_entries: Maximum number of log entries to fetch.

        Returns:
            List of LogEntry objects.
        """
        end_time = end_time or datetime.utcnow()
        client = self.logging_clients[project]

        # Build timestamp filter
        timestamp_filter = (
            f'timestamp >= "{start_time.isoformat()}Z" '
            f'AND timestamp <= "{end_time.isoformat()}Z"'
        )
        full_filter = f"{filter_expr} AND {timestamp_filter}" if filter_expr else timestamp_filter

        entries = []
        for entry in client.list_entries(
            filter_=full_filter,
            max_results=max_entries,
            order_by=cloud_logging.DESCENDING,
        ):
            entries.append(
                LogEntry(
                    project=project,
                    timestamp=entry.timestamp,
                    severity=entry.severity,
                    resource=entry.resource.type,
                    labels=dict(entry.labels) if entry.labels else {},
                    payload=entry.payload,
                    trace_id=entry.trace,
                    span_id=entry.span_id,
                )
            )

        return entries

    async def correlate_events(self, logs: list[LogEntry]) -> list[dict]:
        """Correlate events across services using the correlation engine."""
        return await self.correlation_engine.correlate(logs)

    async def analyze_root_cause(
        self,
        logs: list[LogEntry],
        correlations: list[dict],
        incident_description: str,
    ) -> RootCauseAnalysis:
        """Use Gemini to analyze root cause from log evidence."""
        # Prepare context for Gemini
        log_summary = self._summarize_logs_for_analysis(logs)
        correlation_summary = self._format_correlations(correlations)

        prompt = f"""Analyze the following incident and determine the root cause.

Incident Description: {incident_description}

Log Summary:
{log_summary}

Correlated Events:
{correlation_summary}

Provide:
1. Most likely root cause
2. Confidence level (high/medium/low)
3. Supporting evidence from logs
4. Contributing factors
5. Impact assessment
"""

        response = await self.gemini_model.generate_content_async(prompt)
        analysis_text = response.text

        # Parse Gemini response into structured format
        return self._parse_root_cause_analysis(analysis_text)

    async def find_similar_incidents(self, root_cause: RootCauseAnalysis) -> list[Incident]:
        """Find similar historical incidents based on root cause patterns."""
        # This would integrate with an incident database or search through historical logs
        # Placeholder implementation
        return []

    async def generate_remediation_steps(
        self,
        root_cause: RootCauseAnalysis,
        similar_incidents: list[Incident],
    ) -> list[str]:
        """Generate prioritized remediation steps using Gemini."""
        similar_text = "\n".join(
            f"- {inc.title}: {inc.resolution}" for inc in similar_incidents
        ) or "No similar incidents found."

        prompt = f"""Based on the following root cause analysis, provide prioritized remediation steps.

Root Cause: {root_cause.cause}
Confidence: {root_cause.confidence}
Evidence: {root_cause.evidence}

Similar Past Incidents:
{similar_text}

Provide 5-7 actionable remediation steps, prioritized by impact and urgency.
Format each step with priority (P0/P1/P2) and estimated time to implement.
"""

        response = await self.gemini_model.generate_content_async(prompt)
        return self._parse_remediation_steps(response.text)

    async def generate_report(
        self,
        result: InvestigationResult,
        format: str = "markdown",
    ) -> IncidentReport:
        """Generate a comprehensive incident report."""
        return await self.report_generator.generate(
            result=result,
            format=format,
            model=self.gemini_model,
        )

    def _summarize_logs_for_analysis(self, logs: list[LogEntry]) -> str:
        """Create a summary of logs suitable for Gemini analysis."""
        # Group by severity and resource
        error_logs = [l for l in logs if l.severity in ("ERROR", "CRITICAL")]
        summary_lines = []

        summary_lines.append(f"Total entries: {len(logs)}")
        summary_lines.append(f"Error/Critical entries: {len(error_logs)}")

        # Add sample error messages
        for log in error_logs[:20]:
            summary_lines.append(
                f"[{log.timestamp}] {log.severity} {log.resource}: {str(log.payload)[:200]}"
            )

        return "\n".join(summary_lines)

    def _format_correlations(self, correlations: list[dict]) -> str:
        """Format correlations for prompt."""
        return "\n".join(str(c) for c in correlations[:10])

    def _parse_root_cause_analysis(self, text: str) -> RootCauseAnalysis:
        """Parse Gemini response into RootCauseAnalysis."""
        # Simplified parsing - in production, use structured output
        return RootCauseAnalysis(
            cause=text.split("\n")[0] if text else "Unable to determine",
            confidence="medium",
            evidence=[],
            contributing_factors=[],
            impact="Under investigation",
            raw_analysis=text,
        )

    def _parse_remediation_steps(self, text: str) -> list[str]:
        """Parse remediation steps from Gemini response."""
        lines = text.strip().split("\n")
        return [line.strip() for line in lines if line.strip()]
