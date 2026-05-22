import os
import subprocess
import re
from .logger import logger

def extract_patch(raw_patch: str) -> str:
    """Extract a unified diff from AI output, stripping markdown formatting."""
    # Sometimes AI wraps the patch in ```diff ... ```
    match = re.search(r'```(?:diff|patch)?\n(.*?)\n```', raw_patch, re.DOTALL)
    if match:
        return match.group(1).strip()
    return raw_patch.strip()

def save_patch(patch_content: str, project_root: str, task_id: int) -> str:
    """Save the patch to .rodok/patches/."""
    patch_dir = os.path.join(project_root, ".rodok", "patches")
    os.makedirs(patch_dir, exist_ok=True)
    
    filepath = os.path.join(patch_dir, f"task-{task_id}.patch")
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(patch_content)
    
    logger.info(f"Patch saved to {filepath}")
    return filepath

def validate_patch(patch_path: str, project_root: str) -> bool:
    """Run git apply --check to ensure the patch applies cleanly."""
    try:
        res = subprocess.run(
            ["git", "apply", "--check", patch_path],
            cwd=project_root,
            capture_output=True,
            text=True
        )
        if res.returncode == 0:
            logger.info("Patch check passed (git apply --check)")
            return True
        else:
            logger.error("Patch check failed:")
            logger.error(res.stderr)
            return False
    except Exception as e:
        logger.error(f"Failed to check patch: {e}")
        return False

def apply_patch(patch_path: str, project_root: str) -> bool:
    """Run git apply to modify files."""
    try:
        res = subprocess.run(
            ["git", "apply", patch_path],
            cwd=project_root,
            capture_output=True,
            text=True
        )
        if res.returncode == 0:
            logger.info("Patch applied successfully.")
            return True
        else:
            logger.error("Failed to apply patch:")
            logger.error(res.stderr)
            return False
    except Exception as e:
        logger.error(f"Failed to apply patch: {e}")
        return False
