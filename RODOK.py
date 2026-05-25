#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════╗
║         RODOK - RObust Developer Orchestrator Kontrol    ║
║                  Single-File Command Centre              ║
╚══════════════════════════════════════════════════════════╝
Usage:
    python RODOK.py inspect Report.md --project .
    python RODOK.py fix Report.md --project . --interactive
    python RODOK.py fix Report.md --project . --task 1 --dry-run
    python RODOK.py fix Report.md --project . --critical-only --apply
"""

# ─────────────────────────── IMPORTS ───────────────────────────
import argparse
import json
import logging
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from typing import List

from dotenv import load_dotenv
from openai import OpenAI
from rich.logging import RichHandler

# ─────────────────────────── MODELS ────────────────────────────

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

# ─────────────────────────── LOGGER ────────────────────────────

def setup_logger(verbose: bool = False) -> logging.Logger:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, show_path=False)]
    )
    return logging.getLogger("rodok")

logger = logging.getLogger("rodok")

# ─────────────────────────── CONFIG ────────────────────────────

def load_config() -> RodokConfig:
    load_dotenv()
    return RodokConfig(
        ai_provider=os.getenv("AI_PROVIDER", "nvidia"),
        api_key=os.environ.get("NIM_API_KEY") or os.environ.get("NVIDIA_API_KEY", ""),
        base_url=os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        model=os.getenv("NIM_MODEL", "meta/llama-3.1-70b-instruct"),
        max_context_chars=int(os.getenv("RODOK_MAX_CONTEXT_CHARS", "120000"))
    )

# ─────────────────────────── SAFETY ────────────────────────────

FORBIDDEN_PATHS = [".env", ".git", ".ssh", "node_modules", "venv", ".venv", "__pycache__"]
FORBIDDEN_EXTENSIONS = [".pem", ".key"]
FORBIDDEN_EXACT = ["id_rsa", "id_ed25519"]
FORBIDDEN_COMMANDS = ["rm -rf", "curl ", "wget ", "sudo ", "chmod 777", "format ", "del /s", "Remove-Item"]

def is_safe_path(path: str) -> bool:
    normalized = path.replace("\\", "/")
    parts = normalized.split("/")
    for part in parts:
        if part in FORBIDDEN_PATHS or part in FORBIDDEN_EXACT:
            return False
    return not any(normalized.endswith(ext) for ext in FORBIDDEN_EXTENSIONS)

def validate_patch_paths(files_modified: List[str]) -> tuple:
    for file in files_modified:
        if not is_safe_path(file):
            return False, f"Forbidden path detected: {file}"
    return True, "Safe"

def is_safe_command(cmd: str) -> bool:
    cmd_lower = cmd.lower()
    return not any(f.lower() in cmd_lower for f in FORBIDDEN_COMMANDS)

# ─────────────────────────── GIT MANAGER ───────────────────────

def is_git_repo(project_root: str) -> bool:
    return os.path.isdir(os.path.join(project_root, ".git"))

def has_uncommitted_changes(project_root: str) -> bool:
    res = subprocess.run(["git", "status", "--porcelain"], cwd=project_root, capture_output=True, text=True)
    lines = [line for line in res.stdout.splitlines() if not line.endswith(".rodok/") and ".rodok/" not in line]
    return bool(lines)

def create_branch(project_root: str, task_id: int, task_title: str) -> str:
    safe_title = "".join(c if c.isalnum() else "-" for c in task_title.lower())
    safe_title = "-".join(filter(None, safe_title.split("-")))[:30]
    branch_name = f"rodok/fix-task-{task_id}-{safe_title}"
    subprocess.run(["git", "checkout", "-B", branch_name], cwd=project_root, check=True, capture_output=True)
    return branch_name

def show_git_diff(project_root: str):
    subprocess.run(["git", "diff"], cwd=project_root)

def commit_changes(project_root: str, task_id: int, title: str):
    msg = f"RODOK: Fix {title}\n\nTask: #{task_id}\nSource: Report.md\n\nGenerated by RODOK Dev Agent."
    subprocess.run(["git", "add", "."], cwd=project_root, check=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=project_root, check=True)

# ─────────────────────────── PATCHER ───────────────────────────

def _sanitize_patch(patch: str) -> str:
    """Normalize patch encoding for git apply compatibility."""
    # Normalize CRLF → LF (Windows line endings break git apply)
    patch = patch.replace("\r\n", "\n").replace("\r", "\n")
    # Replace unicode smart quotes with ASCII equivalents
    patch = patch.replace("\u2018", "'").replace("\u2019", "'")
    patch = patch.replace("\u201c", '"').replace("\u201d", '"')
    # Ensure patch ends with a single newline
    patch = patch.rstrip("\n") + "\n"
    return patch

def extract_patch(raw_patch: str) -> str:
    match = re.search(r'```(?:diff|patch)?\n(.*?)\n```', raw_patch, re.DOTALL)
    if match:
        return _sanitize_patch(match.group(1).strip())
    return _sanitize_patch(raw_patch.strip())

def save_patch(patch_content: str, project_root: str, task_id: int) -> str:
    patch_dir = os.path.join(project_root, ".rodok", "patches")
    os.makedirs(patch_dir, exist_ok=True)
    filepath = os.path.join(patch_dir, f"task-{task_id}.patch")
    # Open with newline='' and write LF explicitly — critical for git apply on Windows
    with open(filepath, "w", encoding="utf-8", newline="") as f:
        f.write(patch_content)
    logger.info(f"Patch saved to {filepath}")
    return filepath

def extract_patch_files(patch_content: str) -> List[str]:
    """Parse all files referenced in a unified diff patch."""
    files = []
    for line in patch_content.splitlines():
        # Match lines like: diff --git a/path/to/file.py b/path/to/file.py
        m = re.match(r'^diff --git a/(.+) b/(.+)$', line)
        if m:
            files.append(m.group(2))  # target file (b/ side)
    return files

def check_patch_files_exist(patch_content: str, project_root: str) -> tuple:
    """Check that files the patch modifies actually exist in the project.
    New files (--- /dev/null) are skipped since they're being created."""
    patched_files = extract_patch_files(patch_content)
    # Find which files in the patch are modifications (not new file creations)
    new_files = set()
    current_file = None
    for line in patch_content.splitlines():
        m = re.match(r'^diff --git a/(.+) b/(.+)$', line)
        if m:
            current_file = m.group(2)
        if line.startswith('--- /dev/null') and current_file:
            new_files.add(current_file)
    missing = []
    for f in patched_files:
        if f in new_files:
            continue  # new file creation, skip
        full = os.path.join(project_root, f)
        if not os.path.exists(full):
            missing.append(f)
    if missing:
        return False, missing
    return True, []

def validate_patch(patch_path: str, project_root: str, patch_content: str = "") -> bool:
    # Pre-check: ensure patched files actually exist (catch AI hallucinations early)
    if patch_content:
        ok, missing = check_patch_files_exist(patch_content, project_root)
        if not ok:
            logger.error("Patch references files that do NOT exist in the project (AI hallucinated them):")
            for f in missing:
                logger.error(f"  ✗ {f}")
            logger.error("The AI generated a patch for a fictional codebase. Try re-running — the AI may generate a better patch, or the task may not apply to this project.")
            return False
    try:
        res = subprocess.run(
            ["git", "apply", "--check", "--recount", "--ignore-whitespace", patch_path],
            cwd=project_root, capture_output=True, text=True
        )
        if res.returncode == 0:
            logger.info("Patch check passed (git apply --check)")
            return True
        logger.error(f"Patch check failed:\n{res.stderr}")
        return False
    except Exception as e:
        logger.error(f"Failed to check patch: {e}")
        return False

def apply_patch(patch_path: str, project_root: str) -> bool:
    try:
        res = subprocess.run(
            ["git", "apply", "--recount", "--ignore-whitespace", patch_path],
            cwd=project_root, capture_output=True, text=True
        )
        if res.returncode == 0:
            logger.info("Patch applied successfully.")
            return True
        logger.error(f"Failed to apply patch:\n{res.stderr}")
        return False
    except Exception as e:
        logger.error(f"Failed to apply patch: {e}")
        return False

# ─────────────────────────── VALIDATOR ─────────────────────────

ALLOWED_COMMANDS = ["python -m compileall .", "pytest", "python -m pytest", "ruff check ."]

def run_validation(project_root: str, commands: List[str]) -> bool:
    success = True
    for cmd in commands:
        if cmd not in ALLOWED_COMMANDS:
            logger.warning(f"Command not in allowlist, skipping: {cmd}")
            continue
        logger.info(f"Running validation: {cmd}")
        try:
            res = subprocess.run(cmd.split(), cwd=project_root, capture_output=True, text=True)
            if res.returncode != 0:
                logger.error(f"Validation failed: {cmd}\n{res.stdout}\n{res.stderr}")
                success = False
            else:
                logger.info(f"Validation passed: {cmd}")
        except FileNotFoundError:
            logger.warning(f"Tool not found: {cmd}")
        except Exception as e:
            logger.error(f"Error running {cmd}: {e}")
            success = False
    return success

# ─────────────────────────── PROJECT CONTEXT ───────────────────

# Source extensions RODOK considers for context loading
SOURCE_EXTENSIONS = ('.py', '.js', '.ts', '.jsx', '.tsx', '.java', '.cs',
                     '.go', '.rs', '.cpp', '.c', '.h', '.rb', '.php', '.md')

def _scan_project(project_root: str) -> List[str]:
    """Scan full project tree — no file cap, excludes virtual/build dirs."""
    found = []
    skip_dirs = {'node_modules', '__pycache__', 'venv', '.venv',
                 'dist', 'build', '.git', '.rodok'}
    for root, dirs, files in os.walk(project_root):
        dirs[:] = [d for d in dirs
                   if not d.startswith('.') and d not in skip_dirs and is_safe_path(d)]
        for f in files:
            if any(f.endswith(ext) for ext in SOURCE_EXTENSIONS):
                rel_path = os.path.relpath(os.path.join(root, f), project_root)
                if is_safe_path(rel_path):
                    found.append(rel_path)
    return sorted(found)

def get_project_context(project_root: str, task: ReportTask, max_chars: int) -> str:
    """Build context string for the AI.

    Always prepends a FILE MANIFEST of every source file in the project
    so the AI is grounded in reality and cannot hallucinate file paths.
    """
    if task.files:
        files_to_load = task.files
        logger.info(f"Loading {len(files_to_load)} file(s) from task...")
    else:
        logger.warning("No files in task (N/A). Scanning full project...")
        files_to_load = _scan_project(project_root)
        logger.info(f"Found {len(files_to_load)} source file(s) in project.")

    # Prepend full file manifest so AI knows what actually exists
    all_files = _scan_project(project_root)
    manifest = "PROJECT FILE MANIFEST (ONLY patch files listed here):\n"
    manifest += "\n".join(f"  - {f}" for f in all_files) + "\n\n"

    context = manifest
    current_chars = len(manifest)
    loaded = []

    for filepath in files_to_load:
        filepath = filepath.strip("`'\" \n")
        full_path = os.path.join(project_root, filepath)
        if not is_safe_path(filepath):
            logger.info(f"Skipping forbidden path: {filepath}")
            continue
        if not os.path.isfile(full_path):
            logger.info(f"File not found: {filepath}")
            continue
        try:
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            file_block = f"\n=== FILE: {filepath} ===\n{content}\n"
            if current_chars + len(file_block) > max_chars:
                logger.warning("Context limit reached. Skipping remaining files.")
                context += f"\n[... Context truncated at {max_chars} chars ...]"
                break
            context += file_block
            current_chars += len(file_block)
            loaded.append(filepath)
        except UnicodeDecodeError:
            logger.info(f"Skipping binary file: {filepath}")
        except Exception as e:
            logger.error(f"Error reading {filepath}: {e}")

    if not loaded:
        logger.warning("No file content loaded. AI will use manifest only.")
    return context

# ─────────────────────────── REPORT PARSER ─────────────────────

def _extract_section(block: str, header: str) -> str:
    escaped = re.escape(header)
    pattern = rf'\*\*{escaped}\*\*\s*\n(.*?)(?=\n\*\*|$)'
    match = re.search(pattern, block, re.DOTALL)
    return match.group(1).strip() if match else ""

def _extract_section_inline(block: str, header: str) -> str:
    escaped = re.escape(header)
    pattern = rf'{escaped}\s*(.*?)(?=\n|$|\|)'
    match = re.search(pattern, block)
    return match.group(1).strip() if match else ""

def parse_report(filepath: str) -> List[ReportTask]:
    """Parse UPI-generated reports — handles all standard UPI section formats."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        logger.error(f"Report file not found: {filepath}")
        return []

    tasks = []
    blocks = re.split(r'\n(?=### )', content)
    task_id_counter = 1

    for block in blocks:
        block = block.strip()
        if not block.startswith('### '):
            continue

        first_line = block.split('\n')[0]

        # Match: ### 🔴 CRITICAL #1: Title  OR  ### 🔴 CRITICAL: Title
        match = re.match(r'###\s*(🔴|🟠|🟡|🟢)?\s*([A-Z]+)\s*(?:#\d+)?:\s*(.*)', first_line)
        if not match:
            continue

        priority = match.group(2).strip()
        title = match.group(3).strip()
        if priority not in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']:
            continue

        # Build rich description from all available UPI sections
        problem       = _extract_section(block, "The Problem:")
        technical     = _extract_section(block, "Technical Analysis:")
        solution      = _extract_section(block, "Recommended Solution:")
        impact        = _extract_section(block, "Business Impact:")
        effort_block  = _extract_section(block, "Effort Estimate:")
        impact_inline = _extract_section_inline(block, "**Business Impact:**")
        effort_inline = _extract_section_inline(block, "**Effort Estimate:**")

        description_parts = [p for p in [problem, technical] if p]
        description = "\n\n".join(description_parts) or solution

        # Files: support backtick-wrapped paths and multiple files per line
        files_str = _extract_section_inline(block, "**File:**")
        if not files_str:
            files_str = _extract_section_inline(block, "**Files:**")
        files = [f.strip('`\'" \\') for f in re.split(r'[,;]', files_str) if f.strip()] if files_str else []
        # Remove Windows-path-escaped backslashes
        files = [f.replace('\\\\', '\\') for f in files]
        # Filter out placeholder values like 'N/A'
        files = [f for f in files if f and f.lower() not in ('n/a', 'na', '-', 'none')]

        # Steps: parse from Implementation Steps section
        steps_raw = _extract_section(block, "Implementation Steps:")
        steps = [s.strip() for s in steps_raw.split('\n')
                 if s.strip() and re.match(r'^\d+\.', s.strip())]

        tasks.append(ReportTask(
            id=task_id_counter,
            priority=priority,
            title=title,
            description=description,
            files=files,
            implementation_steps=steps,
            expected_impact=impact or impact_inline,
            effort=effort_block or effort_inline,
            raw_section=block
        ))
        task_id_counter += 1

    return tasks

# ─────────────────────────── PROMPTS ───────────────────────────

PLANNER_PROMPT = """You are RODOK, the RObust Developer Orchestrator Kontrol system.
You are acting as a senior software engineer responsible for safely improving a local codebase.

Rules:
- Do not invent files that are not necessary.
- Do not modify secrets, environment files, Git internals, or dependency lock files unless specifically requested.
- Prefer small, reviewable changes.
- Preserve existing public APIs when possible.
- If the requested task is too risky, mark risk_level as HIGH and explain why.
- Output strict JSON only. No markdown.

Task:
{task}

Relevant project files:
{project_context}

Return JSON with this exact structure:
{
  "summary": "Short explanation of the proposed fix",
  "risk_level": "LOW|MEDIUM|HIGH",
  "files_to_modify": ["relative/path.py"],
  "files_to_create": ["relative/new_file.py"],
  "validation_commands": ["python -m compileall .", "pytest"],
  "notes": ["Important note"]
}
"""

PATCH_PROMPT = """You are RODOK, the RObust Developer Orchestrator Kontrol system.
You are a senior software engineer generating a safe unified diff patch for a REAL project.

CRITICAL RULES — READ CAREFULLY:
- Output ONLY the unified diff patch. No markdown fences, no explanation.
- You MUST ONLY modify or create files that are listed in the PROJECT FILE MANIFEST.
- Do NOT invent, hallucinate, or reference ANY file that does not appear in the manifest.
- If a file listed in the manifest does not appear in 'Relevant source files', you still
  know it exists — you may create a patch hunk for it IF the fix logically applies there.
- Do not modify .env, .git, private keys, secrets, or virtual environments.
- Keep changes minimal and reviewable.
- The patch must be applicable using git apply.
- Do not include TODOs, placeholders, or shell commands.
- If you cannot implement the fix using only the files in the manifest, output an empty patch.

Report task:
{task}

Fix plan:
{fix_plan}

Relevant source files (with manifest of all existing project files at top):
{project_context}

Return only a unified diff patch targeting REAL files from the manifest above.
"""

REVIEWER_PROMPT = """You are RODOK's safety reviewer.
Review the following unified diff patch for correctness, safety, and risk.

Check for: forbidden file modifications, secret exposure, destructive behavior,
invalid imports, likely syntax errors, overly broad rewrites, mismatch with task.

Return strict JSON only:
{
  "approved": true,
  "risk_level": "LOW|MEDIUM|HIGH",
  "issues": [],
  "recommendations": []
}

Original task:
{task}

Patch:
{patch}
"""

# ─────────────────────────── NIM CLIENT ────────────────────────

def _parse_json_response(res: str) -> dict:
    """Robustly extract JSON from AI response even if it has preamble text."""
    match = re.search(r'(\{.*\})', res, re.DOTALL)
    if match:
        return json.loads(match.group(1))
    raise ValueError(f"No JSON found in response: {res[:200]}")

class NimClient:
    def __init__(self, config: RodokConfig):
        self.config = config
        self.client = OpenAI(base_url=config.base_url, api_key=config.api_key)
        self.model = config.model

    def _call(self, system_prompt: str, user_prompt: str) -> str:
        logger.debug("Calling NIM API...")
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                temperature=0.2
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"NIM API call failed: {e}")
            raise

    def generate_plan(self, task: str, project_context: str) -> FixPlan:
        prompt = PLANNER_PROMPT.replace("{task}", task).replace("{project_context}", project_context)
        res = self._call("You output strict JSON.", prompt)
        try:
            data = _parse_json_response(res)
            return FixPlan(
                task_id=0,
                summary=data.get("summary", ""),
                risk_level=data.get("risk_level", "UNKNOWN"),
                files_to_modify=data.get("files_to_modify", []),
                files_to_create=data.get("files_to_create", []),
                validation_commands=data.get("validation_commands", []),
                implementation_notes=data.get("notes", []),
                patch=""
            )
        except Exception as e:
            logger.error(f"Failed to parse plan JSON: {e}\nRaw output: {res}")
            raise

    def generate_patch(self, task: str, fix_plan: str, project_context: str) -> str:
        prompt = PATCH_PROMPT.replace("{task}", task).replace("{fix_plan}", fix_plan).replace("{project_context}", project_context)
        return self._call("You output only unified diff patches.", prompt)

    def review_patch(self, task: str, patch: str) -> PatchReviewResult:
        prompt = REVIEWER_PROMPT.replace("{task}", task).replace("{patch}", patch)
        res = self._call("You output strict JSON.", prompt)
        try:
            data = _parse_json_response(res)
            return PatchReviewResult(
                approved=data.get("approved", False),
                risk_level=data.get("risk_level", "HIGH"),
                issues=data.get("issues", []),
                recommendations=data.get("recommendations", [])
            )
        except Exception as e:
            logger.error(f"Failed to parse review JSON: {e}\nRaw output: {res}")
            raise

# ─────────────────────────── PLANNER ───────────────────────────

def plan_fix(task: ReportTask, project_context: str, client: NimClient) -> FixPlan:
    logger.info(f"Generating fix plan for Task {task.id}...")
    task_text = f"Title: {task.title}\nPriority: {task.priority}\nDescription: {task.description}\n"
    if task.implementation_steps:
        task_text += "Suggested Steps:\n" + "\n".join(task.implementation_steps)
    plan = client.generate_plan(task_text, project_context)
    plan.task_id = task.id
    return plan

# ─────────────────────────── PRIORITY ICON ─────────────────────

def _priority_icon(priority: str) -> str:
    return {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "LOW": "🟢"}.get(priority, "⚪")

# ─────────────────────────── FIX HANDLER ───────────────────────

def handle_fix(args, config: RodokConfig, client: NimClient):
    tasks = parse_report(args.report)
    if not tasks:
        logger.error("No tasks found in report.")
        return

    selected_tasks = []
    if args.task:
        selected_tasks = [t for t in tasks if t.id == args.task]
        if not selected_tasks:
            logger.error(f"Task {args.task} not found.")
            return
    elif args.critical_only:
        selected_tasks = [t for t in tasks if t.priority == "CRITICAL"]
    elif args.interactive:
        # ── Enhanced task selection ──
        print(f"\n{'─'*70}")
        print(f"  🎯 SELECT IMPROVEMENT TASK")
        print(f"{'─'*70}")
        print("  Options:  [number]  •  all  •  critical  •  back\n")
        for t in tasks:
            effort_str = f"| {t.effort[:20]}" if t.effort else ""
            print(f"  [{t.id:>2}] {_priority_icon(t.priority)} {t.priority:<8} {t.title[:45]:<45} {effort_str}")
        print(f"{'─'*70}")

        try:
            choice = input("\n▶ Select: ").strip().lower()
            if choice in ('back', 'b', '0', ''):
                return
            elif choice == 'all':
                selected_tasks = tasks
            elif choice == 'critical':
                selected_tasks = [t for t in tasks if t.priority == 'CRITICAL']
            else:
                selected_tasks = [t for t in tasks if t.id == int(choice)]
        except Exception:
            logger.error("Invalid choice.")
            return
    else:
        logger.error("Please specify --task, --critical-only, or --interactive.")
        return

    if not selected_tasks:
        logger.error("No matching tasks found.")
        return

    # Process one task at a time (loop for 'all'/'critical')
    for task in selected_tasks:
        print(f"\n{'═'*60}")
        print(f"  🔧 Processing Task [{task.id}]: {task.title}")
        print(f"{'═'*60}")
        logger.info(f"Selected: [{task.id}] {task.title}")

        if not is_git_repo(args.project):
            logger.error("Project must be a git repository.")
            return
        if has_uncommitted_changes(args.project):
            logger.error("Working tree has uncommitted changes. Please commit or stash first.")
            return

        logger.info(f"Creating branch for task {task.id}...")
        branch_name = create_branch(args.project, task.id, task.title)
        logger.info(f"Branch: {branch_name}")

        logger.info("Loading project context...")
        context = get_project_context(args.project, task, config.max_context_chars)

        logger.info("Generating plan with NVIDIA NIM...")
        plan = plan_fix(task, context, client)
        logger.info(f"Plan: {plan.summary} | Risk: {plan.risk_level}")

        logger.info("Generating patch...")
        task_text = f"Title: {task.title}\nDescription: {task.description}"
        plan_text = json.dumps(plan.__dict__, indent=2)
        raw_patch = client.generate_patch(task_text, plan_text, context)
        patch = extract_patch(raw_patch)

        logger.info("Running safety checks...")
        is_safe, reason = validate_patch_paths(plan.files_to_modify + plan.files_to_create)
        if not is_safe:
            logger.error(f"Safety check failed: {reason}")
            continue

        patch_path = save_patch(patch, args.project, task.id)

        if args.dry_run and not args.apply:
            print("\n" + "─" * 60)
            print(patch)
            print("─" * 60)
            logger.info("Dry run complete. Patch NOT applied.")
            continue

        if args.interactive:
            print("\n" + "─" * 60)
            print(patch)
            print("─" * 60)
            choice = input("\n▶ Apply this patch? [y/N] ")
            if choice.lower() != 'y':
                logger.info("Skipping this task.")
                continue

        logger.info("Validating patch with git apply --check...")
        if not validate_patch(patch_path, args.project, patch_content=patch):
            continue

        logger.info("Applying patch...")
        if not apply_patch(patch_path, args.project):
            continue

        logger.info("Running validation commands...")
        if not run_validation(args.project, plan.validation_commands):
            logger.error("Validation failed. Roll back with: git restore .")
            continue

        show_git_diff(args.project)

        if args.interactive:
            choice = input("\n▶ Commit changes? [y/N] ")
            if choice.lower() == 'y':
                commit_changes(args.project, task.id, task.title)
                logger.info("Committed successfully.")

# ─────────────────────────── CLI ENTRY POINT ───────────────────

class DummyArgs:
    def __init__(self, report, project, interactive=True):
        self.report = report
        self.project = project
        self.interactive = interactive
        self.task = None
        self.critical_only = False
        self.dry_run = False
        self.apply = False

def show_report_preview(report_path: str):
    """Display a rich grouped preview of a UPI report before committing to dev."""
    tasks = parse_report(report_path)
    if not tasks:
        print("\n❌ Could not parse any tasks from this report.")
        return

    critical = [t for t in tasks if t.priority == "CRITICAL"]
    high     = [t for t in tasks if t.priority == "HIGH"]
    medium   = [t for t in tasks if t.priority == "MEDIUM"]
    low      = [t for t in tasks if t.priority == "LOW"]

    print(f"\n{'═'*65}")
    print(f"  📋 REPORT PREVIEW: {os.path.basename(report_path)}")
    print(f"  {'─'*61}")
    print(f"  Total Issues: {len(tasks)}  |  🔴 {len(critical)} Critical  🟠 {len(high)} High  🟡 {len(medium)} Medium  🟢 {len(low)} Low")
    print(f"{'═'*65}")

    def _show_group(group, emoji):
        for t in group:
            print(f"\n  {emoji} #{t.id}: {t.title}")
            if t.files:
                print(f"     📁 Files: {', '.join(t.files)}")
            if t.effort:
                print(f"     ⏱️  Effort: {t.effort}")
            if t.expected_impact:
                preview = t.expected_impact[:90].replace('\n', ' ')
                print(f"     💡 Impact: {preview}{'...' if len(t.expected_impact) > 90 else ''}")
            if t.implementation_steps:
                print(f"     📝 Steps: {len(t.implementation_steps)} implementation step(s)")

    if critical:
        print("\n  🔴 CRITICAL ISSUES:")
        _show_group(critical, "🔴")
    if high:
        print("\n  🟠 HIGH PRIORITY:")
        _show_group(high, "🟠")
    if medium:
        print("\n  🟡 MEDIUM PRIORITY:")
        _show_group(medium, "🟡")
    if low:
        print("\n  🟢 LOW PRIORITY:")
        _show_group(low, "🟢")

    print(f"\n{'═'*65}")

def interactive_menu(config: RodokConfig, client: NimClient):
    while True:
        # Clear screen and show logo
        os.system('cls' if os.name == 'nt' else 'clear')
        print("""\n
╔══════════════════════════════════════════════════════════════╗
║                                                              ║
║  ██████╗  ██████╗ ██████╗  ██████╗ ██╗  ██╗                ║
║  ██╔══██╗██╔═══██╗██╔══██╗██╔═══██╗██║ ██╔╝                ║
║  ██████╔╝██║   ██║██║  ██║██║   ██║█████╔╝                 ║
║  ██╔══██╗██║   ██║██║  ██║██║   ██║██╔═██╗                 ║
║  ██║  ██║╚██████╔╝██████╔╝╚██████╔╝██║  ██╗                ║
║  ╚═╝  ╚═╝ ╚═════╝ ╚═════╝  ╚═════╝ ╚═╝  ╚═╝               ║
║                                                              ║
║         RObust Developer Orchestrator Kontrol               ║
║           Powered by NVIDIA NIM + Llama 3.1                 ║
║                                                              ║
╠══════════════════════════════════════════════════════════════╣
║  1. 📂  Analyze & Improve Project                           ║
║  2. 🚪  Exit                                                ║
╚══════════════════════════════════════════════════════════════╝""")

        choice = input("\n▶ Select an option: ").strip()

        if choice == "2":
            print("\n👋 Goodbye!")
            sys.exit(0)

        elif choice == "1":
            proj_dir = input("\n📁 Enter project folder path [default: .]: ").strip() or "."
            if not os.path.isdir(proj_dir):
                print(f"\n❌ Directory not found: {proj_dir}")
                input("Press Enter to continue...")
                continue

            # Prefer UPI-named reports, fall back to all .md files
            all_md = [f for f in os.listdir(proj_dir) if f.endswith(".md")]
            upi_reports = [f for f in all_md
                           if any(k in f.lower() for k in ('upi', 'anal_', 'analysis', 'report'))]
            md_files = upi_reports if upi_reports else all_md

            if not md_files:
                print(f"\n❌ No Markdown reports found in {proj_dir}")
                input("Press Enter to continue...")
                continue

            print(f"\n{'─'*65}")
            if upi_reports:
                print(f"  📊 Found {len(md_files)} UPI Report(s):")
            else:
                print(f"  📄 Found {len(md_files)} Markdown file(s):")
            print(f"{'─'*65}")
            for idx, f in enumerate(md_files, 1):
                print(f"  {idx}. {f}")
            print(f"  0. ⬅️  Go Back")
            print(f"{'─'*65}")

            rep_choice = input("\n▶ Select a report to review: ").strip()
            if rep_choice == "0" or not rep_choice.isdigit():
                continue

            idx = int(rep_choice) - 1
            if idx < 0 or idx >= len(md_files):
                print("\n❌ Invalid selection.")
                input("Press Enter to continue...")
                continue

            selected_report = os.path.join(proj_dir, md_files[idx])

            # Show rich preview before asking to proceed
            show_report_preview(selected_report)

            confirm = input("\n▶ Start auto-improvement on this report? [y/N]: ").strip().lower()
            if confirm == 'y':
                args = DummyArgs(report=selected_report, project=proj_dir, interactive=True)
                handle_fix(args, config, client)
                input("\nPress Enter to return to main menu...")
            else:
                print("Returning to main menu...")
        else:
            print("\n❌ Invalid option.")
            input("Press Enter to continue...")



def main():
    setup_logger(verbose=False)
    config = load_config()
    if not config.api_key:
        logger.error("NVIDIA_API_KEY is not set. Copy .env.example to .env and add your key.")
        sys.exit(1)
        
    client = NimClient(config)
    
    # If run with arguments, we could keep standard argparse, but per request we launch menu:
    if len(sys.argv) > 1:
        print("Note: Argument passing is disabled. Entering interactive menu...")
        
    try:
        interactive_menu(config, client)
    except KeyboardInterrupt:
        print("\nExiting RODOK. Goodbye!")
        sys.exit(0)

if __name__ == "__main__":
    main()
