"""Dynamic query builder that translates natural language to Cloud Logging filters."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional


@dataclass
class TimeWindow:
    """Represents a time window for log queries."""
    
    start_time: datetime
    end_time: datetime
    
    @classmethod
    def last_hours(cls, hours: int) -> TimeWindow:
        """Create a time window for the last N hours."""
        end = datetime.utcnow()
        start = end - timedelta(hours=hours)
        return cls(start_time=start, end_time=end)
    
    @classmethod
    def last_minutes(cls, minutes: int) -> TimeWindow:
        """Create a time window for the last N minutes."""
        end = datetime.utcnow()
        start = end - timedelta(minutes=minutes)
        return cls(start_time=start, end_time=end)
    
    def to_filter(self) -> str:
        """Convert to Cloud Logging filter format."""
        start_str = self.start_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        end_str = self.end_time.strftime("%Y-%m-%dT%H:%M:%SZ")
        return f'timestamp >= "{start_str}" AND timestamp <= "{end_str}"'


@dataclass
class QueryBuilder:
    """Builds Cloud Logging filter expressions from natural language or components."""
    
    project_ids: list[str] = field(default_factory=list)
    resource_types: list[str] = field(default_factory=list)
    severity_levels: list[str] = field(default_factory=list)
    text_filters: list[str] = field(default_factory=list)
    label_filters: dict[str, str] = field(default_factory=dict)
    time_window: Optional[TimeWindow] = None
    
    # Common severity level mappings
    SEVERITY_MAP = {
        "error": "ERROR",
        "errors": "ERROR",
        "warning": "WARNING",
        "warnings": "WARNING",
        "critical": "CRITICAL",
        "info": "INFO",
        "debug": "DEBUG",
        "fatal": "EMERGENCY",
    }
    
    # Common resource type patterns
    RESOURCE_PATTERNS = {
        r"cloud\s*run": "cloud_run_revision",
        r"gke|kubernetes": "k8s_container",
        r"compute|vm|instance": "gce_instance",
        r"function|cloud\s*function": "cloud_function",
        r"app\s*engine|gae": "gae_app",
        r"bigquery|bq": "bigquery_resource",
        r"pubsub|pub/sub": "pubsub_topic",
        r"sql|cloudsql": "cloudsql_database",
    }
    
    # Time pattern extraction
    TIME_PATTERNS = [
        (r"last\s+(\d+)\s*hours?", "hours"),
        (r"past\s+(\d+)\s*hours?", "hours"),
        (r"last\s+(\d+)\s*minutes?", "minutes"),
        (r"past\s+(\d+)\s*minutes?", "minutes"),
        (r"last\s+(\d+)\s*days?", "days"),
        (r"past\s+(\d+)\s*days?", "days"),
    ]
    
    def with_project(self, project_id: str) -> QueryBuilder:
        """Add a project ID to query."""
        self.project_ids.append(project_id)
        return self
    
    def with_resource_type(self, resource_type: str) -> QueryBuilder:
        """Add a resource type filter."""
        self.resource_types.append(resource_type)
        return self
    
    def with_severity(self, severity: str) -> QueryBuilder:
        """Add a severity level filter."""
        normalized = self.SEVERITY_MAP.get(severity.lower(), severity.upper())
        if normalized not in self.severity_levels:
            self.severity_levels.append(normalized)
        return self
    
    def with_text(self, text: str) -> QueryBuilder:
        """Add a text search filter."""
        self.text_filters.append(text)
        return self
    
    def with_label(self, key: str, value: str) -> QueryBuilder:
        """Add a label filter."""
        self.label_filters[key] = value
        return self
    
    def with_time_window(self, time_window: TimeWindow) -> QueryBuilder:
        """Set the time window for the query."""
        self.time_window = time_window
        return self
    
    @classmethod
    def from_natural_language(cls, query: str, default_project: Optional[str] = None) -> QueryBuilder:
        """Parse a natural language query into a QueryBuilder."""
        builder = cls()
        query_lower = query.lower()
        
        # Extract time window
        for pattern, unit in cls.TIME_PATTERNS:
            match = re.search(pattern, query_lower)
            if match:
                value = int(match.group(1))
                if unit == "hours":
                    builder.time_window = TimeWindow.last_hours(value)
                elif unit == "minutes":
                    builder.time_window = TimeWindow.last_minutes(value)
                elif unit == "days":
                    builder.time_window = TimeWindow.last_hours(value * 24)
                break
        
        # Default to last hour if no time specified
        if builder.time_window is None:
            builder.time_window = TimeWindow.last_hours(1)
        
        # Extract severity levels
        for keyword, severity in cls.SEVERITY_MAP.items():
            if keyword in query_lower:
                builder.with_severity(severity)
        
        # Extract resource types
        for pattern, resource_type in cls.RESOURCE_PATTERNS.items():
            if re.search(pattern, query_lower):
                builder.with_resource_type(resource_type)
        
        # Extract quoted text for exact matches
        quoted_matches = re.findall(r'["\']([^"\']+)["\']', query)
        for match in quoted_matches:
            builder.with_text(match)
        
        # Add default project if specified
        if default_project:
            builder.with_project(default_project)
        
        return builder
    
    def build(self) -> str:
        """Build the final Cloud Logging filter expression."""
        filters = []
        
        # Add resource type filters
        if self.resource_types:
            if len(self.resource_types) == 1:
                filters.append(f'resource.type = "{self.resource_types[0]}"')
            else:
                type_filters = " OR ".join(
                    f'resource.type = "{rt}"' for rt in self.resource_types
                )
                filters.append(f"({type_filters})")
        
        # Add severity filters
        if self.severity_levels:
            if len(self.severity_levels) == 1:
                filters.append(f"severity = {self.severity_levels[0]}")
            else:
                sev_filters = " OR ".join(
                    f"severity = {sev}" for sev in self.severity_levels
                )
                filters.append(f"({sev_filters})")
        
        # Add text filters
        for text in self.text_filters:
            escaped = text.replace('"', '\\"')
            filters.append(f'textPayload : "{escaped}" OR jsonPayload.message : "{escaped}"')
        
        # Add label filters
        for key, value in self.label_filters.items():
            filters.append(f'labels."{key}" = "{value}"')
        
        # Add time window
        if self.time_window:
            filters.append(self.time_window.to_filter())
        
        return " AND ".join(filters) if filters else ""
    
    def __str__(self) -> str:
        """Return the built filter string."""
        return self.build()
