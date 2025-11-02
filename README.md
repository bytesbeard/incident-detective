# Incident Detective

An intelligent Google ADK agent that autonomously investigates production incidents by correlating Cloud Logging data with Gemini-powered root cause analysis.

## Features

- **Natural Language Queries**: Ask about incidents in plain English, get comprehensive analysis
- **Intelligent Log Correlation**: Automatically identifies causal relationships across services
- **Gemini-Powered Analysis**: Root cause identification with prioritized remediation steps
- **Dynamic Query Builder**: Translates incident descriptions into optimized Cloud Logging filters
- **Report Generation**: Produces markdown/PDF reports with executive summaries and post-mortems

## Installation

```bash
# Clone the repository
git clone https://github.com/your-org/incident-detective.git
cd incident-detective

# Create virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -e .
```

## Configuration

Set up your Google Cloud credentials:

```bash
export GOOGLE_CLOUD_PROJECT="your-project-id"
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/service-account.json"
```

## Usage

### Start the Agent

```bash
# Run the interactive agent
python -m incident_detective.agent

# Or with a specific query
python -m incident_detective.agent --query "Investigate 500 errors in payment-service last 2 hours"
```

### Example Queries

```python
from incident_detective import IncidentDetective

detective = IncidentDetective(projects=["prod-project-1", "prod-project-2"])

# Investigate an incident
result = await detective.investigate(
    "Users reporting checkout failures since 3pm PST"
)

# Generate incident report
report = await detective.generate_report(result, format="markdown")
print(report)
```

### CLI Examples

```bash
# Investigate with natural language
incident-detective investigate "API latency spike in us-central1"

# Generate report from previous investigation
incident-detective report --incident-id INC-2024-001 --format pdf

# List recent incidents
incident-detective list --hours 24
```

## License

Apache 2.0
