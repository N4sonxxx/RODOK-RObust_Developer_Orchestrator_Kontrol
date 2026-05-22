import os
from typing import List
from .models import ReportTask
from .safety import is_safe_path
from .logger import logger

def get_project_context(project_root: str, task: ReportTask, max_chars: int) -> str:
    """Load relevant files from the project based on the task."""
    context = ""
    current_chars = 0
    
    files_to_load = task.files
    
    if not files_to_load:
        logger.warning("No files specified in task. Scanning lightly...")
        files_to_load = _scan_lightly(project_root)
        
    for filepath in files_to_load:
        # Sanitize path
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
                logger.warning(f"Context limit reached. Skipping remaining files.")
                context += f"\n[... Context truncated at {max_chars} chars ...]"
                break
                
            context += file_block
            current_chars += len(file_block)
            
        except UnicodeDecodeError:
            logger.info(f"Skipping binary/non-utf8 file: {filepath}")
        except Exception as e:
            logger.error(f"Error reading {filepath}: {e}")
            
    return context

def _scan_lightly(project_root: str) -> List[str]:
    """Fallback if no files are explicitly listed."""
    found = []
    for root, dirs, files in os.walk(project_root):
        # Exclude hidden and forbidden dirs
        dirs[:] = [d for d in dirs if not d.startswith('.') and is_safe_path(d)]
        for f in files:
            if f.endswith('.py') or f.endswith('.md'):
                rel_path = os.path.relpath(os.path.join(root, f), project_root)
                if is_safe_path(rel_path):
                    found.append(rel_path)
            if len(found) >= 10:
                return found
    return found
