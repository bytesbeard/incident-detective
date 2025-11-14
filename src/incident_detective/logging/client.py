"""Cloud Logging client for fetching and managing log entries."""

from __future__ import annotations

import logging
from typing import AsyncIterator, Optional

from google.cloud import logging as cloud_logging
from google.cloud.logging_v2 import entries
from google.api_core import exceptions as gcp_exceptions

from ..core.models import LogEntry, LogSeverity
from .query_builder import QueryBuilder, TimeWindow

logger = logging.getLogger(__name__)


class LoggingClient:
    """Client for interacting with Google Cloud Logging."""
    
    def __init__(
        self,
        project_ids: Optional[list[str]] = None,
        credentials: Optional[object] = None,
    ):
        """Initialize the logging client.
        
        Args:
            project_ids: List of GCP project IDs to query logs from.
            credentials: Optional credentials for authentication.
        """
        self._clients: dict[str, cloud_logging.Client] = {}
        self._default_project_ids = project_ids or []
        self._credentials = credentials
    
    def _get_client(self, project_id: str) -> cloud_logging.Client:
        """Get or create a logging client for a project."""
        if project_id not in self._clients:
            self._clients[project_id] = cloud_logging.Client(
                project=project_id,
                credentials=self._credentials,
            )
        return self._clients[project_id]
    
    def _convert_entry(self, entry: entries.LogEntry) -> LogEntry:
        """Convert a Cloud Logging entry to our internal model."""
        # Extract message from various payload types
        message = ""
        structured_data = {}
        
        if hasattr(entry, "text_payload") and entry.text_payload:
            message = entry.text_payload
        elif hasattr(entry, "json_payload") and entry.json_payload:
            structured_data = dict(entry.json_payload)
            message = structured_data.get("message", str(structured_data))
        elif hasattr(entry, "proto_payload") and entry.proto_payload:
            message = str(entry.proto_payload)
        
        # Map severity
        severity_map = {
            "DEBUG": LogSeverity.DEBUG,
            "INFO": LogSeverity.INFO,
            "NOTICE": LogSeverity.INFO,
            "WARNING": LogSeverity.WARNING,
            "ERROR": LogSeverity.ERROR,
            "CRITICAL": LogSeverity.CRITICAL,
            "ALERT": LogSeverity.CRITICAL,
            "EMERGENCY": LogSeverity.CRITICAL,
        }
        severity = severity_map.get(
            str(entry.severity) if entry.severity else "INFO",
            LogSeverity.INFO
        )
        
        # Extract resource information
        resource_type = ""
        resource_labels = {}
        if entry.resource:
            resource_type = entry.resource.type or ""
            resource_labels = dict(entry.resource.labels) if entry.resource.labels else {}
        
        return LogEntry(
            timestamp=entry.timestamp,
            severity=severity,
            message=message,
            resource_type=resource_type,
            resource_labels=resource_labels,
            labels=dict(entry.labels) if entry.labels else {},
            trace_id=entry.trace if hasattr(entry, "trace") else None,
            span_id=entry.span_id if hasattr(entry, "span_id") else None,
            structured_data=structured_data,
            log_name=entry.log_name or "",
            insert_id=entry.insert_id or "",
        )
    
    async def fetch_logs(
        self,
        query: QueryBuilder | str,
        project_ids: Optional[list[str]] = None,
        max_entries: int = 1000,
    ) -> list[LogEntry]:
        """Fetch logs matching the given query.
        
        Args:
            query: A QueryBuilder instance or raw filter string.
            project_ids: Optional list of project IDs (overrides defaults).
            max_entries: Maximum number of entries to return.
            
        Returns:
            List of LogEntry objects matching the query.
        """
        filter_str = str(query) if isinstance(query, QueryBuilder) else query
        projects = project_ids or self._default_project_ids
        
        if not projects:
            raise ValueError("No project IDs specified for log query")
        
        all_entries: list[LogEntry] = []
        
        for project_id in projects:
            try:
                client = self._get_client(project_id)
                logger.info(f"Fetching logs from project {project_id} with filter: {filter_str}")
                
                # Use synchronous iteration (Cloud Logging SDK is not async)
                entries_iter = client.list_entries(
                    filter_=filter_str,
                    max_results=max_entries,
                    order_by=cloud_logging.DESCENDING,
                )
                
                for entry in entries_iter:
                    if len(all_entries) >= max_entries:
                        break
                    all_entries.append(self._convert_entry(entry))
                    
            except gcp_exceptions.PermissionDenied:
                logger.warning(f"Permission denied for project {project_id}")
            except gcp_exceptions.NotFound:
                logger.warning(f"Project {project_id} not found")
            except Exception as e:
                logger.error(f"Error fetching logs from {project_id}: {e}")
        
        # Sort all entries by timestamp descending
        all_entries.sort(key=lambda e: e.timestamp, reverse=True)
        
        return all_entries[:max_entries]
    
    async def fetch_logs_for_incident(
        self,
        description: str,
        project_ids: Optional[list[str]] = None,
        time_window_hours: int = 1,
        max_entries: int = 500,
    ) -> list[LogEntry]:
        """Fetch logs relevant to an incident description.
        
        Uses natural language parsing to build an appropriate query.
        
        Args:
            description: Natural language description of the incident.
            project_ids: Optional list of project IDs to query.
            time_window_hours: Default time window if not specified in description.
            max_entries: Maximum number of entries to return.
            
        Returns:
            List of LogEntry objects relevant to the incident.
        """
        projects = project_ids or self._default_project_ids
        default_project = projects[0] if projects else None
        
        query = QueryBuilder.from_natural_language(description, default_project)
        
        # If no time window was extracted, use the default
        if query.time_window is None:
            query.time_window = TimeWindow.last_hours(time_window_hours)
        
        # If no severity was specified, default to ERROR and above
        if not query.severity_levels:
            query.with_severity("ERROR")
            query.with_severity("CRITICAL")
        
        return await self.fetch_logs(query, projects, max_entries)
    
    async def get_related_logs(
        self,
        log_entry: LogEntry,
        time_range_minutes: int = 5,
        max_entries: int = 100,
    ) -> list[LogEntry]:
        """Fetch logs related to a specific log entry.
        
        Finds logs with the same trace ID, resource, or within the time range.
        
        Args:
            log_entry: The log entry to find related logs for.
            time_range_minutes: Minutes before and after to search.
            max_entries: Maximum number of entries to return.
            
        Returns:
            List of related LogEntry objects.
        """
        query = QueryBuilder()
        
        # Set time window around the log entry
        from datetime import timedelta
        start = log_entry.timestamp - timedelta(minutes=time_range_minutes)
        end = log_entry.timestamp + timedelta(minutes=time_range_minutes)
        query.time_window = TimeWindow(start_time=start, end_time=end)
        
        # Add resource type if available
        if log_entry.resource_type:
            query.with_resource_type(log_entry.resource_type)
        
        # Extract project from log name
        project_id = None
        if log_entry.log_name and "/" in log_entry.log_name:
            parts = log_entry.log_name.split("/")
            if len(parts) >= 2 and parts[0] == "projects":
                project_id = parts[1]
        
        projects = [project_id] if project_id else self._default_project_ids
        
        return await self.fetch_logs(query, projects, max_entries)
