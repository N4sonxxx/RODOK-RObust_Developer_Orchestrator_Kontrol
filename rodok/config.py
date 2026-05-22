import os
from dotenv import load_dotenv
from .models import RodokConfig

def load_config() -> RodokConfig:
    load_dotenv()
    
    api_key = os.environ.get("NVIDIA_API_KEY", "")
    
    return RodokConfig(
        ai_provider=os.getenv("AI_PROVIDER", "nvidia"),
        api_key=api_key,
        base_url=os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1"),
        model=os.getenv("NIM_MODEL", "meta/llama-3.1-70b-instruct"),
        max_context_chars=int(os.getenv("RODOK_MAX_CONTEXT_CHARS", "120000"))
    )
