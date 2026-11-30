"""All settings come from environment variables so nothing is hard-coded."""
import os

def llm_provider() -> str:
    return os.getenv("LLM_PROVIDER", "mock")  # mock | ollama | gemini

def database_url() -> str:
    return os.getenv("DATABASE_URL", "sqlite:///./reqassist.db")

def ollama_url() -> str:
    return os.getenv("OLLAMA_URL", "http://localhost:11434")

def ollama_model() -> str:
    return os.getenv("OLLAMA_MODEL", "llama3.2")

def gemini_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")

def gemini_model() -> str:
    # Check Google AI Studio for the current free-tier model name if this 404s.
    return os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

def api_key() -> str:
    """Used later to protect the approve endpoint (QA-SE-01)."""
    return os.getenv("REVIEWER_API_KEY", "dev-reviewer-key")
