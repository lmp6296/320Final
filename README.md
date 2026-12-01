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

For review actions, configure `REVIEWER_API_KEY` before starting the service. There is no
default reviewer key; approval and revision actions return an error until one is configured.
Open http://localhost:8000/ for the reviewer interface, or use `/docs` for the API.

When `LLM_PROVIDER=gemini`, each submission and re-analysis requires the caller to explicitly
set `allow_external_llm` to `true` (the reviewer interface provides a consent checkbox). The
consent choice is stored with the input or revision decision. Reviewers must explicitly
acknowledge unresolved findings before approving requirements with findings.

The scenario evaluator uses the mock provider by default. To run it with Gemini, explicitly
opt in on that invocation with `python -m scripts.evaluate --allow-external-llm`.
