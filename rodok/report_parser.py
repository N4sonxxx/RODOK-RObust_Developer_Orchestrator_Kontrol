import re
from typing import List

from .models import ReportTask
from .logger import logger

def parse_report(filepath: str) -> List[ReportTask]:
    """Parse a UPI-generated Report.md and extract improvement tasks."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        logger.error(f"Report file not found: {filepath}")
        return []

    tasks = []
    
    # We look for headings like "### 🔴 CRITICAL #1: Title"
    # or "### 🟠 HIGH #2: Title" etc.
    # We'll split the content by "### " and process each block that looks like a task.
    
    blocks = re.split(r'\n(?=### )', content)
    
    task_id_counter = 1
    
    for block in blocks:
        block = block.strip()
        if not block.startswith('### '):
            continue
            
        # Match priority icon/text and title
        match = re.match(r'###\s*(🔴|🟠|🟡|🟢)?\s*([A-Z]+)\s*#\d*:\s*(.*)', block.split('\n')[0])
        if not match:
            # Try matching without the # number
            match = re.match(r'###\s*(🔴|🟠|🟡|🟢)?\s*([A-Z]+)\s*:\s*(.*)', block.split('\n')[0])
            if not match:
                continue
                
        priority = match.group(2).strip()
        title = match.group(3).strip()
        
        if priority not in ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW']:
            continue
            
        # Extract fields using regex
        description = _extract_section(block, "The Problem:")
        if not description:
             description = _extract_section(block, "Technical Analysis:")
             
        files_str = _extract_section_inline(block, "**File:**")
        files = [f.strip('` ') for f in files_str.split(',')] if files_str else []
        
        steps_raw = _extract_section(block, "Implementation Steps:")
        steps = [s.strip() for s in steps_raw.split('\n') if s.strip() and re.match(r'^\d+\.', s.strip())]
        
        impact = _extract_section_inline(block, "**Business Impact:**")
        effort = _extract_section_inline(block, "**Effort Estimate:**")
        
        task = ReportTask(
            id=task_id_counter,
            priority=priority,
            title=title,
            description=description,
            files=files,
            implementation_steps=steps,
            expected_impact=impact,
            effort=effort,
            raw_section=block
        )
        tasks.append(task)
        task_id_counter += 1
        
    return tasks

def _extract_section(block: str, header: str) -> str:
    """Extract multi-line section following a specific header until the next bold header."""
    escaped_header = re.escape(header)
    pattern = rf'\*\*{escaped_header}\*\*\s*\n(.*?)(?=\n\*\*|$)'
    match = re.search(pattern, block, re.DOTALL)
    if match:
        return match.group(1).strip()
    return ""

def _extract_section_inline(block: str, header: str) -> str:
    """Extract inline text following a specific header."""
    escaped_header = re.escape(header)
    pattern = rf'{escaped_header}\s*(.*?)(?=\n|$|\|)'
    match = re.search(pattern, block)
    if match:
        return match.group(1).strip()
    return ""
