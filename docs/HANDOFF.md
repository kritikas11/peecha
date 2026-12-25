# Handoff: research so far

> **Update, 25 Dec 2026:** the project is now **Peecha** (see `DESIGN.md`). The calling agent described below was not chosen. The hackathon facts, scoring, costs and links here still apply.
>
> Ideas dropped: Beech Mein (translator; weak Track 5 fit and needs a Tamil speaker), friends mode (an AI asking friends for money felt awkward), and matching bank statements by default (people would not trust it).

Researched 24 Dec 2026 from the pages linked below. Nothing has been built, and no Sarvam API has been tested yet.

## My goal
Build one substantial project that teaches me the full workflow of an AI system: APIs, system design, agents, orchestration, evals, testing, MCP, skills and connectors. Claude helps with most of the code; I own and can explain the design.

## Hackathon facts
- Page: https://www.sarvam.ai/year-end-hackathon | FAQ: https://www.sarvam.ai/year-end-hackathon/faq
- Runs 12 AM IST Dec 25 to 12 AM IST Dec 30, so **Dec 29 is the last full day**.
- Solo or a team of up to 4. One track is chosen at submission. Each track has one winner.
- 1,000 credits for the hackathon, on top of the 100 I already had.
- Final submission details will be posted on Discord before the end. The website's update form is only for leaderboard points.
- **To confirm:** Luma showed registration as closed. Check that my name is on the leaderboard; if not, ask in #community-corner on Discord.

### Scoring
Judges' review is 90%. The leaderboard is 10%, out of 100 points:
| Points | For |
|---|---|
| 25 | Progress: Started 5, Building 15, Shipped 25 |
| 30 | 10 per Sarvam product the public code uses, up to 3 |
| 15 | 3 per day with a commit, up to 5 days |
| 20 | 10 per social post, up to 2. Tag @SarvamAI and @SarvamForDevs, add #SarvamYearEndHackathon |
| 10 | Product feedback form: https://tally.so/r/EqK2bo |

"Shipped" needs a README with setup steps plus a working link or demo video. The GitHub repo must be public.

## Tracks
1. Read More Books: help people read more and remember it
2. Hit the Gym: a fitness or health habit app
3. Save More Money: help people spend smarter and save more
4. Learn a New Skill: a tutor or practice app
5. **Stop Procrastinating: an agent that gets everyday tasks done for you (recommended)**
6. Call Family More: keep people close to family and friends (runner-up)
7. Post More Online: the most engaging social post about the build
8. Beta Testers: test unreleased Sarvam models; access comes by email

Why Track 5: it is the only brief that asks for an agent, so orchestration, tools, MCP and evals are the project itself. It is probably crowded, so the idea must stand out.

## Earlier idea, not chosen: calling agent
An agent that makes the calls you avoid. Example, in Hinglish: "Geyser kharab hai, kal 5 baje ke baad koi technician chahiye, 500 rupaye tak." It calls three technicians in their language, compares offers, asks for approval, then books one.

```
User (voice) -> Planner -> Caller agents x3 -> Checker -> USER APPROVES -> Booking call
                   ^------------ memory + call logs ------------v
```

| Part | Possible Sarvam product |
|---|---|
| Voice input | Saaras speech to text (`saaras:v4`) |
| Planner | `sarvam-105b`, with tool calling |
| Caller | Sarvam Voice Agents |
| Checker | Sarvam Prism (Decisions API: yes/no, choice and score, with probabilities) |
| Evals | Voice Agents tests: simulated callers and an AI judge |
| MCP | Sarvam's MCP servers while building, plus our own "make a call" tool |

Eval ideas: rude, vague, overpriced or wrong-language shopkeepers; the agent must not go over budget or book without approval.

Two web searches did not find a consumer app in India that calls shops on a user's behalf. The products found mostly serve businesses. This is not proof that none exists.

**Runner-up (Track 6):** a family-calling agent. AI check-in calls for elderly parents already exist (for example Saathi and ChecKin), so it would need a fresh angle.

## Risks
1. **Calling rules:** TRAI tightened its rules on automated calls in September 2026. How they apply to one-off personal calls is unconfirmed, so call only people who have agreed. Summary: https://www.policyedge.in/p/trai-finalises-new-spam-rules-covering-ai-detection-robocalls-and-consumer-appeals
2. **Phone number:** renting one from Sarvam needs KYC, open to individuals; approval time is unknown. Build for the browser first using the Web SDK, and add real calls if approved.

## Costs (pay as you go, before GST)
- Voice agent: INR 3.50 a minute, each call rounded up to a full minute
- Sarvam telephony: INR 0.20 per 30 seconds
- Phone number: INR 59 per 30 days
- Simulated test: INR 2 per run
- Speech to text: INR 0.49 a minute | Text to speech (`bulbul:v4-flash`): INR 2 per 1,000 characters
- `sarvam-105b`: INR 10 input and INR 25 output per 1M tokens | `sarvam-prism`: INR 4 per 1M input tokens

One hour of phone calls plus 60 simulated tests is about INR 355.

Pay-as-you-go limits: 4 calls at once, 20 calls started per minute.

## Links
- Docs index: https://docs.sarvam.ai/llms.txt
- Dashboard and API keys: https://indus.sarvam.ai
- Voice Agents: https://docs.sarvam.ai/voice-agents/overview.md
- Voice Agents tests: https://docs.sarvam.ai/voice-agents/build/tests.md
- Web SDK: https://docs.sarvam.ai/voice-agents/deploy/sdks/web.md
- Decisions API (Prism): https://docs.sarvam.ai/api/token-factory/decisions-api.md
- Managed Agents (an alternative way to run agents): https://docs.sarvam.ai/managed-agents/overview.md

### Optional tools for Claude Code (ask me before adding)
- Docs search, no key: `claude mcp add --transport http sarvam-docs https://docs.sarvam.ai/_mcp/server`
- Voice Agents, needs Sarvam sign-in: `claude mcp add --transport http sarvam-voice-agents https://mcp.sarvam.ai/voice-agents`
- Sarvam skills: `npx skills add sarvamai/skills`

### Learning
- Claude Code 101 (1.5 hr): https://academy.claude.com/courses/claude-code-101
- Introduction to evals (1 hr): https://academy.claude.com/courses/introduction-to-evals
- Introduction to MCP (1 hr): https://academy.claude.com/courses/introduction-to-model-context-protocol
- Agent skills (1 hr): https://academy.claude.com/courses/introduction-to-agent-skills
- Subagents (30 min): https://academy.claude.com/courses/introduction-to-subagents
- Building effective agents: https://www.anthropic.com/research/building-effective-agents
- Evals for AI agents: https://www.anthropic.com/research/demystifying-evals-for-ai-agents

## Still to do
1. Check that my name is on the leaderboard
2. Check that the 1,000 credits show in the Indus dashboard
3. Confirm RBI and railway refund rules from official text before adding them
