import argparse
import sys
import json
from .config import load_config
from .logger import setup_logger, logger
from .report_parser import parse_report
from .project_context import get_project_context
from .nim_client import NimClient
from .planner import plan_fix
from .patcher import extract_patch, save_patch, validate_patch, apply_patch
from .safety import validate_patch_paths
from .validator import run_validation
from .git_manager import is_git_repo, has_uncommitted_changes, create_branch, show_git_diff, commit_changes

def main():
    parser = argparse.ArgumentParser(prog="rodok", description="RODOK - RObust Developer Orchestrator Kontrol")
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # Inspect
    inspect_parser = subparsers.add_parser("inspect", help="Inspect a report file")
    inspect_parser.add_parser_args()
    
    # Fix
    fix_parser = subparsers.add_parser("fix", help="Fix issues based on a report")
    fix_parser.add_parser_args()
    fix_parser.add_argument("--dry-run", action="store_true", help="Generate plan and patch but do not apply")
    fix_parser.add_argument("--interactive", action="store_true", help="Interactively choose tasks")
    fix_parser.add_argument("--task", type=int, help="Specific task ID to fix")
    fix_parser.add_argument("--critical-only", action="store_true", help="Only fix CRITICAL tasks")
    fix_parser.add_argument("--apply", action="store_true", help="Apply the patch")
    
    args = parser.parse_args()
    
    setup_logger(verbose=False)
    
    config = load_config()
    if not config.api_key:
        logger.error("NVIDIA_API_KEY environment variable is missing.")
        sys.exit(1)
        
    client = NimClient(config)
    
    if args.command == "inspect":
        tasks = parse_report(args.report)
        print(f"Found {len(tasks)} tasks:\n")
        for t in tasks:
            print(f"[{t.id}] {'🔴' if t.priority == 'CRITICAL' else '🟠' if t.priority == 'HIGH' else '🟡' if t.priority == 'MEDIUM' else '🟢'} {t.priority} - {t.title}")
        sys.exit(0)
        
    elif args.command == "fix":
        handle_fix(args, config, client)

def handle_fix(args, config, client):
    tasks = parse_report(args.report)
    if not tasks:
        logger.error("No tasks found in report.")
        sys.exit(1)
        
    selected_tasks = []
    if args.task:
        selected_tasks = [t for t in tasks if t.id == args.task]
        if not selected_tasks:
            logger.error(f"Task {args.task} not found.")
            sys.exit(1)
    elif args.critical_only:
        selected_tasks = [t for t in tasks if t.priority == "CRITICAL"]
    elif args.interactive:
        print(f"Found {len(tasks)} tasks:\n")
        for t in tasks:
            print(f"[{t.id}] {'🔴' if t.priority == 'CRITICAL' else '🟠' if t.priority == 'HIGH' else '🟡' if t.priority == 'MEDIUM' else '🟢'} {t.priority} - {t.title}")
        try:
            choice = input("\nSelect task to fix: ")
            selected_tasks = [t for t in tasks if t.id == int(choice)]
        except Exception:
            logger.error("Invalid choice.")
            sys.exit(1)
    else:
        logger.error("Please specify --task, --critical-only, or --interactive.")
        sys.exit(1)
        
    task = selected_tasks[0]
    
    if not is_git_repo(args.project):
        logger.error("Project must be a git repository.")
        sys.exit(1)
        
    if has_uncommitted_changes(args.project):
        logger.error("Working tree has uncommitted changes. Please commit or stash first.")
        sys.exit(1)
        
    logger.info(f"Creating branch for task {task.id}...")
    branch_name = create_branch(args.project, task.id, task.title)
    
    logger.info("Loading context...")
    context = get_project_context(args.project, task, config.max_context_chars)
    
    logger.info("Generating plan with NVIDIA NIM...")
    plan = plan_fix(task, context, client)
    
    logger.info("Generating patch...")
    task_text = f"Title: {task.title}\nDescription: {task.description}"
    plan_text = json.dumps(plan.__dict__, indent=2)
    raw_patch = client.generate_patch(task_text, plan_text, context)
    
    patch = extract_patch(raw_patch)
    
    logger.info("Running safety checks...")
    is_safe, reason = validate_patch_paths(plan.files_to_modify + plan.files_to_create)
    if not is_safe:
        logger.error(f"Safety check failed: {reason}")
        sys.exit(1)
        
    patch_path = save_patch(patch, args.project, task.id)
    
    if args.dry_run and not args.apply:
        logger.info("Dry run complete.")
        sys.exit(0)
        
    if args.interactive:
        choice = input("Apply patch? [y/N] ")
        if choice.lower() != 'y':
            logger.info("Aborted.")
            sys.exit(0)
            
    logger.info("Validating patch with git apply --check...")
    if not validate_patch(patch_path, args.project):
        sys.exit(1)
        
    logger.info("Applying patch...")
    if not apply_patch(patch_path, args.project):
        sys.exit(1)
        
    logger.info("Running validation commands...")
    if not run_validation(args.project, plan.validation_commands):
        logger.error("Validation failed. You can rollback using git restore.")
        sys.exit(1)
        
    show_git_diff(args.project)
    
    if args.interactive:
        choice = input("Commit changes? [y/N] ")
        if choice.lower() == 'y':
            commit_changes(args.project, task.id, task.title)
            logger.info("Committed successfully.")

def _add_parser_args(parser):
    parser.add_argument("report", help="Path to Report.md")
    parser.add_argument("--project", required=True, help="Path to project root")

argparse.ArgumentParser.add_parser_args = _add_parser_args
