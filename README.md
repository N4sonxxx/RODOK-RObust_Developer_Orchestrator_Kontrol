# RODOK
RObust Developer Orchestrator Kontrol

RODOK is a local Dev AI Agent that reads a UPI-generated Report.md file, extracts recommended code/project improvements, analyzes the local project files, uses NVIDIA NIM API as the AI reasoning backend, generates safe fix plans and unified diff patches, applies those patches locally, validates the project, and shows the developer a Git diff for review.

## Setup

```bash
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and fill in your API key.

## Usage

```bash
# Inspect the report to see tasks
python -m rodok inspect Report.md --project .

# Dry-run fixing a specific task
python -m rodok fix Report.md --project . --task 1 --dry-run

# Interactive fixing
python -m rodok fix Report.md --project . --interactive

# Apply critical tasks only
python -m rodok fix Report.md --project . --critical-only --apply
```
