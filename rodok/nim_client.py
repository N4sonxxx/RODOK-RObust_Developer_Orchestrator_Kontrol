import json
from openai import OpenAI
from .models import RodokConfig, FixPlan, PatchReviewResult
from .logger import logger
from .prompts.planner_prompt import PLANNER_PROMPT
from .prompts.patch_prompt import PATCH_PROMPT
from .prompts.reviewer_prompt import REVIEWER_PROMPT

class NimClient:
    def __init__(self, config: RodokConfig):
        self.config = config
        self.client = OpenAI(
            base_url=config.base_url,
            api_key=config.api_key
        )
        self.model = config.model

    def _call(self, system_prompt: str, user_prompt: str, require_json: bool = False) -> str:
        logger.debug("Calling NIM API...")
        try:
            kwargs = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ],
                "temperature": 0.2
            }
            # NIM may not always support response_format={"type": "json_object"}
            # if we get errors, we can fallback to normal string completion
            # For now, let's just use normal completion and parse it.
            
            response = self.client.chat.completions.create(**kwargs)
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"NIM API call failed: {e}")
            raise

    def generate_plan(self, task: str, project_context: str) -> FixPlan:
        prompt = PLANNER_PROMPT.replace("{task}", task).replace("{project_context}", project_context)
        res = self._call("You output strict JSON.", prompt)
        
        # Parse JSON
        try:
            # strip markdown blocks if any
            clean_res = res.strip()
            if clean_res.startswith("```json"):
                clean_res = clean_res[7:]
            if clean_res.endswith("```"):
                clean_res = clean_res[:-3]
                
            data = json.loads(clean_res.strip())
            return FixPlan(
                task_id=0, # to be set later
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
        prompt = PATCH_PROMPT.replace("{task}", task)\
                             .replace("{fix_plan}", fix_plan)\
                             .replace("{project_context}", project_context)
        return self._call("You output only unified diff patches.", prompt)

    def review_patch(self, task: str, patch: str) -> PatchReviewResult:
        prompt = REVIEWER_PROMPT.replace("{task}", task).replace("{patch}", patch)
        res = self._call("You output strict JSON.", prompt)
        try:
            clean_res = res.strip()
            if clean_res.startswith("```json"):
                clean_res = clean_res[7:]
            if clean_res.endswith("```"):
                clean_res = clean_res[:-3]
                
            data = json.loads(clean_res.strip())
            return PatchReviewResult(
                approved=data.get("approved", False),
                risk_level=data.get("risk_level", "HIGH"),
                issues=data.get("issues", []),
                recommendations=data.get("recommendations", [])
            )
        except Exception as e:
            logger.error(f"Failed to parse review JSON: {e}\nRaw output: {res}")
            raise
