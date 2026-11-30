# Requirements Engineering Assistant

## Setup
    python -m venv .venv
    .venv\Scripts\activate        # Windows   (Mac/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    pytest                        # should pass with the mock LLM
    uvicorn app.main:app --reload # open http://localhost:8000/docs

## Choosing an LLM (all free)
    LLM_PROVIDER=mock      # default, offline, no setup
    LLM_PROVIDER=ollama    # install Ollama, `ollama pull llama3.2`
    LLM_PROVIDER=gemini    # set GEMINI_API_KEY from Google AI Studio (free tier)
