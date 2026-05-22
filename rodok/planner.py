import json
from .models import ReportTask, FixPlan
from .nim_client import NimClient
from .logger import logger

def plan_fix(task: ReportTask, project_context: str, client: NimClient) -> FixPlan:
    """Ask AI to generate a fix plan based on the task and project context."""
    logger.info(f"Generating fix plan for Task {task.id}...")
    
    # task text
    task_text = f"Title: {task.title}\nPriority: {task.priority}\nDescription: {task.description}\n"
    if task.implementation_steps:
        task_text += "Suggested Steps:\n" + "\n".join(task.implementation_steps)
        
    plan = client.generate_plan(task_text, project_context)
    plan.task_id = task.id
    return plan
