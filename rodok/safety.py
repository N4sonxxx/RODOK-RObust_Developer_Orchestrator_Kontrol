import os
from typing import List

FORBIDDEN_PATHS = [
    ".env",
    ".git",
    ".ssh",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__"
]

FORBIDDEN_EXTENSIONS = [
    ".pem",
    ".key"
]

FORBIDDEN_EXACT = [
    "id_rsa",
    "id_ed25519"
]

FORBIDDEN_COMMANDS = [
    "rm -rf",
    "curl ",
    "wget ",
    "sudo ",
    "chmod 777",
    "format ",
    "del /s",
    "Remove-Item"
]

def is_safe_path(path: str) -> bool:
    """Check if a path is safe to modify or read."""
    # Normalize path for checking
    normalized = path.replace("\\", "/")
    parts = normalized.split("/")
    
    # Check exact forbidden names and forbidden directories anywhere in path
    for part in parts:
        if part in FORBIDDEN_PATHS:
            return False
        if part in FORBIDDEN_EXACT:
            return False
        
    # Check extensions
    for ext in FORBIDDEN_EXTENSIONS:
        if normalized.endswith(ext):
            return False
            
    return True

def validate_patch_paths(files_modified: List[str]) -> tuple[bool, str]:
    """Ensure a patch only modifies safe files."""
    for file in files_modified:
        if not is_safe_path(file):
            return False, f"Forbidden path detected: {file}"
    return True, "Safe"

def is_safe_command(cmd: str) -> bool:
    """Check if an AI-generated command looks dangerous."""
    cmd_lower = cmd.lower()
    for forbidden in FORBIDDEN_COMMANDS:
        if forbidden.lower() in cmd_lower:
            return False
    return True
