import subprocess
from typing import List
from .logger import logger

ALLOWED_COMMANDS = [
    "python -m compileall .",
    "pytest",
    "python -m pytest",
    "ruff check ."
]

def run_validation(project_root: str, commands: List[str]) -> bool:
    success = True
    for cmd in commands:
        if cmd not in ALLOWED_COMMANDS:
            logger.warning(f"Command not in allowlist, skipping: {cmd}")
            continue
            
        logger.info(f"Running validation: {cmd}")
        try:
            res = subprocess.run(
                cmd.split(),
                cwd=project_root,
                capture_output=True,
                text=True
            )
            if res.returncode != 0:
                logger.error(f"Validation failed: {cmd}")
                logger.error(res.stdout)
                logger.error(res.stderr)
                success = False
            else:
                logger.info(f"Validation passed: {cmd}")
        except FileNotFoundError:
            logger.warning(f"Tool not found to run command: {cmd}")
        except Exception as e:
            logger.error(f"Error running command {cmd}: {e}")
            success = False
            
    return success
