# Sarvam Year-End Hackathon project

Read `docs/DESIGN.md` at the start of a session: it is the approved design. `docs/HANDOFF.md` holds the hackathon facts, scoring and Sarvam prices.

## Status
- Project: **Peecha**, Track 5 "Stop Procrastinating". It watches refund promises and chases them until paid. Free trials and autopay are the second case type.
- Design approved 25 Dec 2026. Day 1 done 25 Dec 2026: privacy filter, credit limiter, promise finder, first 10 evals. The packages listed in the design are approved, inside `.venv` only.
- Day 2 done 26 Dec 2026: planner (`app/planner.py`), reply reader (Prism), case history, 40 promise and 30 reply evals. Scores per run are in `evals/results/`.
- Day 3 done 26 Dec 2026: case agent, fact check, orchestrator, pretend company, web page with "skip days" (`python -m app.main --demo --fresh`).
- Day 4 done 27 Dec 2026: free trials (`app/trials.py`), screenshots, updates in the user's chosen language with voice, "what left my laptop" page.
- Day 5, 29 Dec 2026: demo video made and linked in the README. Its source is in `private/video/`.
- Submitted to the hackathon on 29 Dec 2026, Track 5. Not deployed; the live link given is the demo video.
- Dropped 27 Dec 2026: the MCP server and the `run-evals` skill. Do not propose them again for this version; the reason is in `docs/DESIGN.md`.
- A discussion is not permission to build. Build only after a clear go-ahead. Judge answers live in `private/`, which is never uploaded.

## How to work with me
- I own the system design; Claude writes most of the code. Before building a part, explain what it does, why it is designed that way and the alternatives, in plain language.
- I am learning APIs, agents, orchestration, evals, MCP, skills and connectors. Point out when we use one and what it is for.
- Ask before installing anything or looking at files outside this folder.

## Rules
- Never ask me to paste an API key in chat. The key goes in `.env` as `SARVAM_API_KEY`. `.env` must be in `.gitignore` before the first commit, because the repo will be public.
- Never send anything to a company without my approval. Never ask for a bank login, card number, PIN or OTP.
- Use invented personal details in tests, demos and the public repo.
- Refunds must work fully before trial cases start.
- At the end of each work session, commit and push to the public `peecha` repo, after checking that no private files, keys or personal details are included.
- Never ask for my real messages. Use invented ones.
- I will not spend any money. 1,100 credits is the total. The app must stop itself at 600, with a daily limit of 150. (Account confirmed at 1,100 credits on 25 Dec 2026.)

## Sarvam AI
Before writing or changing code that calls Sarvam AI, read
https://docs.sarvam.ai/api/developer-tools/build-with-ai.md and follow its
"Instructions for AI agents".
Look up every endpoint, parameter and model ID in the docs (append `.md` to a
page URL, or use the sarvam-docs MCP server) instead of relying on memory.
Use the official `sarvamai` SDK and read the key from SARVAM_API_KEY.
With `sarvam-105b`, strict JSON output needs `reasoning_effort="none"`: with thinking on, our tests got empty or endless answers.
