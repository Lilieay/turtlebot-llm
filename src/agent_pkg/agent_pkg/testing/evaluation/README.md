# Intent evaluation

The development split contains examples used while building the prompt. The held-out split contains separate utterances. Do not change held-out expectations to match a model response or tune the prompt against that split and continue calling it held out.

Each case specifies the expected outcome category. Navigation cases also specify the exact internal destination. Clarification and unsupported responses are compared by category, without matching generated wording. Provider failures and invalid responses count as failed cases.

A request rejecting a booth without selecting another destination is labeled clarification. Requests for multiple booths are also labeled clarification. Returning to the system home point is unsupported for visitor requests.

Run from the repository root after installing dependencies:

```bash
source .venv/bin/activate
PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}" \
  python -m agent_pkg.testing.intent_evaluation --split development
```

Run the held-out split separately when the development behavior is acceptable:

```bash
PYTHONPATH="$PWD/src/agent_pkg${PYTHONPATH:+:$PYTHONPATH}" \
  python -m agent_pkg.testing.intent_evaluation --split held_out
```

Each command makes one real Groq request per case, using `openai/gpt-oss-20b` by default. `GROQ_API_KEY` must be available through the environment or the project `.env`. Results go to the terminal. No result files or credentials are written.

A passing offline fake-model test verifies the evaluation code. It does not establish the accuracy of the real model. A score from these small fixed splits does not establish production reliability.
