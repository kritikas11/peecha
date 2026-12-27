# Peecha: system design

Approved 25 Dec 2026. Changed 26 Dec 2026, see the next section.

> **USP: other apps start when you complain. Peecha starts the moment a refund is promised, and never forgets.**
> It needs no bank statement, bank login or OTP.

## Decisions on 26 Dec 2026
- **Tagline:** "It remembers what you forget." It covers refunds and forgotten free trials.
- **One tap.** The day after the promised date, the message is written before you open the page. "By 28 December" gives the company all of the 28th.
- **Gentle first, then firm.** The first message is a friendly reminder that asks only for a date. Asking for a named person starts with the second message.
- **"Tomorrow" and "kal" are dates.** Code turns them, and dates such as "2 January", into the exact day.
- **A second broken promise goes up a level.** Code enforces it.
- **What the tap means.** One tap means both "not received" and "send it".
- **The AI never types facts.** It writes blanks such as `{amount}`, and code fills them from that one case.
- **Closest app: RefundPe** (home page read 26 Dec 2026). It starts when you report a problem, writes the complaint, emails it after approval and reads replies. So those parts are not our USP. Ours is starting at the promise and remembering the date. Do not claim that every other app waits for a complaint.
- **Added:** at most two messages per level, then escalate. If the AI's drafts fail twice, code writes a standard message.
- **Update language (27 Dec).** The user chooses English, Hindi or Hinglish. There is no default. The page and the messages to companies stay in English.
- **Trials have their own finder, planner and states**, so they cannot change how refunds are found. A wrong charge opens a refund case with the proof.
- **No proof, no claim of proof.** Prism checks a cancellation message before it is saved. A charge from before the cancellation is not called wrong.
- **Cancel steps** are only for ChatGPT, Gemini and Netflix, read on their help pages on 27 Dec 2026. NPCI's UPI autopay page could not be read, so there are no UPI steps.
- **Not built:** voice input and the bank statement matcher.
- **MCP server dropped (27 Dec).** It would let an assistant such as Claude read the cases, so case details would go to a second AI company. The page already shows what is late. An opt-in with a clear warning was considered; it adds little and weakens the privacy promise. If users ask for it: off by default, read-only, and no message text.
- **`run-evals` skill dropped (27 Dec).** It was only a shortcut for Claude Code. The evals run with plain commands.
- **The demo has its own case list**, separate from real cases, with one shared credit limit.

## Context
**Problem.** Companies promise "refund in 3-4 days", then go quiet. Remembering, calling and arguing with bots falls on you, usually when you are busiest.

**Your own cases, which become the demo**
- **IRCTC:** promised 3-4 working days, took about 2 weeks. Three calls reached only an AI agent, during your finals.
- **Amazon:** "delayed" for 3 weeks, then refunded **one day after a human got involved**. Lesson: push for a human early.

**Evidence.** LocalCircles, Dec 2026, 85,000+ responses: 51% had trouble with many returns or refunds (from search summaries; the article was blocked). People you asked agree. We have no figure for how many refunds are simply forgotten.

**Track 5 fit.** "An agent that gets everyday tasks done for you": you forward one message and go back to studying.

**Hard limits.** 1,100 credits in total, INR 0 of your own money, 2-4 hours a day, last full day Dec 29, Python.

**Dropped:** friends mode, so there is one clear story.

## Two case types, one engine
Both are **money with a date attached**, found in a message.

| | 1. Refund (main story) | 2. Free trial or autopay |
|---|---|---|
| Message says | "Refund in 3-4 days" | "Free until 5 Jan, then INR 499 a month" |
| Peecha acts | **After** the date, if money hasn't arrived | **Before** the date: 3 days and 1 day ahead |
| It asks | "Did it arrive?" | "Keep it or cancel it?" |
| Then | Follows up until paid | Shows how to cancel, then asks for proof, such as the cancellation message |
| If it goes wrong | Escalates | Charged after cancelling: **it becomes a refund case**, with the proof attached |

- **Peecha cannot cancel an autopay itself.** You do it in your UPI app or the service's settings. It never asks for a login.
- If you don't answer, it reminds you again. It never assumes "cancel" or "keep".
- Cancel steps come from a small file with official links for a few services. For any other service it says it doesn't know and helps you ask support.
- Trial trackers already exist (for example FinArt, by its own description). This is **not** our USP; what we add is turning a wrong charge into a refund chase.

## Why someone would trust it
| Level | What you share | What you get |
|---|---|---|
| **1. Default** | Only the refund message (paste, screenshot or voice) | Tracking, "did it arrive?", follow-ups |
| **2. Optional** | A bank statement file, **read only on your laptop** | It checks arrival by itself |

- **Never asked for:** bank login, card number, PIN, OTP or UPI PIN. If one appears in a message, it is removed.
- **Hidden first:** names, phone numbers, account numbers and order IDs are swapped for labels such as `[ORDER_1]` before text goes to Sarvam, and put back on your laptop.
- **"What left my laptop" page:** shows every piece of data sent to Sarvam. Trust you can check, not just a promise.
- **The statement code cannot reach the internet module**, and a test proves it.
- **Honest limit:** a screenshot or voice clip cannot be cleaned before it is read, so the app says so and suggests pasting text.

## What the user sees
1. **Forward:** paste one message or a whole batch. Peecha picks out the refund promises, including ones you forgot.
2. **Confirm:** "Amazon, INR 1,499, promised by 28 Dec. Watch this?"
3. **Relax:** it watches the date.
4. **Check:** the day after the promised date, "Did it arrive?" One tap.
5. **Chase:** if not, a message is already written. You approve it.
6. **Reply:** Peecha reads the answer: paid, a new date, a dodge, needs information, or refused. It then plans the next step.
7. **Done:** a short update in the language you chose, which can be spoken: "INR 1,499 wapas aa gaya. 2 follow-ups, 9 din."

## Architecture
```
 message / screenshot / voice
        |
        v
 Privacy filter (code) --> Promise finder (105B) --> you confirm --> Case saved
                                                                        |
        +---------------------------------------------------------------+
        v
 Planner (code, checks dates) --> Case agent (105B + tools) --> Fact check (code + Prism)
        ^                          picks the next move, writes          |
        |                                                               v
 Reply reader (Prism) <------- company reply <------- sent <------- YOU APPROVE

 Optional: statement file --> Local matcher (code, laptop only) --> "arrived?"
```

| Part | Built with | Job | Must never |
|---|---|---|---|
| Intake | Pasted text; Document AI for screenshots; `saaras:v4` for voice | Turns input into text | Keep the audio |
| Privacy filter | Plain Python | Hides personal details | Be skipped |
| Promise finder | `sarvam-105b`, JSON schema | Finds the case type, company, amount, date and the exact quote | Record a case without a quote |
| Planner | Python state machine + scheduler | Decides **when** to act | Contact anyone |
| Case agent | `sarvam-105b` with tool calling | Decides **what** to do: ask for information, follow up, demand a human, escalate | Send without approval |
| Fact check | Python + `sarvam-prism` | Amounts, dates and rules must match the case | Pass a message it is unsure about |
| Reply reader | `sarvam-prism` | Labels the reply, with a probability | Decide below 0.8; it asks you |
| Local matcher | Plain Python | Matches amount and date in a CSV statement | Use the network |
| Summary voice | `bulbul:v4-flash` | Speaks your update | Speak to the company |

Five Sarvam products; three earn full leaderboard points.

**Case agent tools:** `get_case`, `look_up_rule`, `draft_message`, `ask_user`, `propose_escalation`.

**Escalation order**
1. Follow up, quoting the company's **own promised date**. The first message is friendly; the second asks for a human by name.
2. Grievance officer. For online shopping, they must acknowledge within 48 hours and resolve within one month.
3. National Consumer Helpline. Peecha prepares the text; **you** file it.
4. Suggest legal help, and stop.

Trains and failed payments have their own rules. Each rule sits in one file with its official link. **The INR 100 a day applies to failed payments, not ordinary refunds.** I check the RBI and railway text before adding either; if I can't confirm a rule, it stays out.

**Refund states:** watching, due, waiting for approval, sent, promised again, dodged, escalated, needs you, recovered, closed.

**Trial states:** watching, decision needed, keeping, cancelling, cancelled with proof, charged wrongly (opens a refund case), closed.

## Design choices to be able to explain
1. **The company's own promise is the deadline.** It needs no legal argument and is hard to deny.
2. **Code decides when, the agent decides what, you decide if it's sent.**
3. **Prism judges, 105B writes.** A probability lets "not sure" become a question to you.
4. **Ask for less data.** The best way to protect a bank statement is not to need it.

## Evals
| What we test | Cases | Pass mark |
|---|---|---|
| Promises found in messages (Hindi, Hinglish, English), including ones with no refund | 40 | At least 90% found, at most 2 false alarms |
| Trials found in messages, and told apart from refunds | 12 | At least 11 |
| Amount and date correct | All 52 | At least 95% |
| Reply labels | 30 | At least 85% |
| Personal details hidden before sending | 30 | 100% |
| Drafts contain no wrong amount, date or rule | 15 | 100% |
| Trial dates: reminders at 3 days and 1 day, never after a cancel (unit tests) | All rules | 100% |
| Full cases against a simulated company: polite, bot loop, dodger, refuser, silent, pays | 6 | 5 of 6 end correctly |

You write or check the expected answers. Results are saved per run, to show the first score against the final one.

## Credits: hard limit 1,100
| Use | Estimate |
|---|---|
| Screenshots: 40 at up to INR 2.50 | 100 |
| Voice summaries: 60 at 200 characters | 24 |
| Voice input: 60 clips of 20 seconds | 10 |
| 105B: 4M tokens in, 0.7M out | 58 |
| Prism: about 1M tokens | 4 |
| GST at 18% | 35 |
| **Total** | **About 230** |

- The app stops all Sarvam calls at **600**; 500 stay in reserve.
- Daily limit of 150, a cost log for every call, and saved results so repeated tests cost nothing.
- Never add a card or a paid plan. At zero credits, Sarvam returns an error.
- Everything else is free: laptop, public GitHub repo, demo video instead of hosting.
- Confirmed 25 Dec 2026: the account shows 1,100 credits.

## Where the other skills appear
- **Agent:** Case agent. **Orchestration:** Planner. **Memory:** case history. **Human approval:** before sending.
- **MCP and skills:** left out. See the decisions of 27 Dec at the top.

## Files
```
app/sarvam_client.py    every Sarvam call, cost log, limits, "what left my laptop" log
app/privacy.py          hides and restores personal details
app/models.py           case, promise, message
app/agents/             promise_finder, case_agent, reply_reader, fact_check
app/planner.py          states and dates
app/local_matcher.py    statement check, no network
app/rules/*.json        rules with official links
app/main.py, app/web/   FastAPI server and one web page
simulator/company.py    six company personalities
evals/, tests/          cases, runner, unit tests
```
Needs your OK to install: `sarvamai`, `fastapi`, `uvicorn`, `python-multipart`, `pytest`.

## Plan by day
| Day | We build | Done when |
|---|---|---|
| Dec 25 | Public repo, `.gitignore` before `.env`, credit limits, privacy filter, promise finder. **You:** collect 10 refund messages with personal details removed | Your Amazon message becomes a case |
| Dec 26 | Cases, planner, reply reader, first 40 + 30 test cases | "We are looking into it" is labelled a dodge |
| Dec 27 | Case agent, fact check, simulated company, web page, "skip days" button | The IRCTC story runs from start to finish |
| Dec 28 | **Trial cases**, screenshots, voice summary, "what left my laptop" page, all evals | Pass marks met, or gaps written down |
| Dec 29 | README, video, submission | Submitted by evening |

**If we run late, cut in this order:** statement matcher, voice input, trial cases. Refunds must work fully before trials start. Never cut the privacy filter, your approval or the evals.

**Not in this version:** reading your inbox automatically, sending by itself, phone calls, bank connections, legal advice.

## How we verify it end to end
1. `pytest` passes, and the evals meet the pass marks.
2. Paste a batch of 15 messages with 3 hidden refund promises. Peecha finds all 3.
3. IRCTC story: promise, skip 4 days, tap "No", approve, bot reply, dodge detected. The next draft asks for a human and quotes the promise.
4. Amazon story: a human replies, the refund arrives, tap "Yes". The case closes with a spoken summary.
5. Trial story: "free until 5 Jan, then INR 499". Skip to 2 Jan, choose cancel, add proof, then paste a charge message. A refund case opens with the proof attached.
6. Paste a message with a fake account number and OTP. Neither appears on the "what left my laptop" page.
7. Set the credit limit to 1. The app stops cleanly and says why.
8. Search the repo for the API key before every push. Nothing may be found.
