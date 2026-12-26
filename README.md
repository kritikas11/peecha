# Peecha

**Peecha: it remembers what you forget.** It remembers the refund a company promised you, and follows up until you get it.

You do not come to Peecha to complain. You give it the company's message once, on the day the refund is promised, and forget about it. It never needs a bank login, card number, PIN or OTP.

Built for the Sarvam Year-End Hackathon, Track 5: Stop Procrastinating.

> **Status, 26 Dec 2026: work in progress.** The full refund story works on the web page, from promise to payment. Free trials, screenshots and voice come next. See [What works today](#what-works-today).

## The problem

A company says "refund in 3-4 days" and then goes quiet. Remembering the date, checking your account and arguing with a chatbot all fall on you, usually when you are busiest.

## The idea

1. **Forward** the message. Peecha finds the refund promise, even in a pasted batch.
2. **Relax.** It watches the date the company gave.
3. **Check.** On that date it asks one thing: did the money arrive?
4. **Chase.** The follow-up is already written. One tap says "not received, send it".
5. **Read the reply.** It works out whether the answer is a payment, a new date, a request, a refusal or a dodge, then plans the next step.

## What works today

| Part | Status |
|---|---|
| Privacy filter: hides personal details before text leaves the laptop | Working |
| Promise finder: company, amount, date and exact quote | Working |
| Planner: tracks dates and decides when something is due | Working |
| Reply reader: labels a company's reply, with a probability | Working |
| Case history, credit limits and a log of everything sent | Working |
| Case agent: writes follow-ups and decides when to escalate | Working |
| Fact check on every draft | Working |
| Web page, and a pretend company for the demo | Working |
| Screenshots, spoken Hindi updates, free-trial reminders | Planned |
| MCP server, to ask an assistant "which refunds are late?" | Planned |

## Languages

Peecha reads messages in **English, Hindi and Hinglish**. All three are covered by the evals.

## How Sarvam AI is used

| Product | API | Job in Peecha |
|---|---|---|
| **Sarvam 105B** | Chat Completions, strict JSON | Reads messages and pulls out refund promises. Also reads new dates in replies. |
| **Sarvam 105B** | Chat Completions, tool calling | Runs the case agent, which decides the next move and writes the message |
| **Sarvam Prism** | Decisions API | Labels a reply as paid, new date, dodge, needs information or refused. Also checks each draft for invented claims and threats |

Planned: **Document AI** for screenshots, **Saaras** for voice input and **Bulbul** for spoken updates.

Prism gives a probability with each label. Below 80%, Peecha asks the user instead of guessing.

## How it works

```
message --> privacy filter --> promise finder --> you confirm --> case saved
              (code)            (Sarvam 105B)                        |
                                                                     v
          reply reader <-- company reply <-- YOU APPROVE <-- fact check <-- case agent <-- planner
         (Sarvam Prism)                                  (code + Prism)  (Sarvam 105B)  (code)
               |                                                                          ^
               +--------------------------------------------------------------------------+
```

**Design choices**

- **The company's own promise is the deadline.** It is hard to deny.
- **Code decides when, AI reads, you decide what is sent.** Dates are too important to leave to a model.
- **The AI never types a fact.** It writes blanks such as `{amount}` and `{promised_date}`, and code fills them from that one case. Drafts with typed numbers or dates are rejected.
- **The agent has no way to send anything**, cannot see other cases, and can go up only one level at a time: support, grievance officer, National Consumer Helpline.
- **If the AI fails its check twice,** code writes a plain standard message from confirmed facts.
- **Every quote is checked.** If the model's quote is not in the original message, the promise is dropped.
- **A company saying "paid" never closes a case.** Only you can say the money arrived.

## Privacy

- Phone numbers, emails, UPI IDs, and account, card and order numbers become labels such as `[ORDER_1]` before text is sent. The real values stay on the laptop.
- OTPs, PINs and passwords that the filter recognises are deleted.
- All Sarvam calls go through one file, which accepts only filtered text and logs what was sent.
- **Known limit:** names are hidden only after a greeting ("Dear Asha") or when you list them with `--hide`. Use `--preview` to see what would be sent.

## Eval results

Run on 26 Dec 2026 with real Sarvam calls. Every run is saved in [`evals/results`](evals/results).

| Test | First run | Latest |
|---|---|---|
| Refund promises found (first 40 messages, now 46) | 32/32 | 38/38 |
| Amount and date correct | 32/32 | 38/38 |
| False alarms | 0 | 0 |
| Reply labels correct | 27/30 | 31/33 |
| New dates read from replies | 4/6 | 8/8 |
| Case agent makes a sensible choice (15 situations) | 8/15 | 15/15 |
| Finished messages with no wrong number | 7/7 | 14/14 |
| Bad drafts stopped by the fact check | 8/8 | 12/12 |
| Good drafts allowed by the fact check | 4/4 | 8/8 |
| Full stories against the pretend company | 6/6 | 6/6 |

For replies, neither wrong label was above the 80% cut-off, so both would have gone to the user.

**Read these with care:** the messages are invented, the sets are small, and we improved the reply reader and the case agent after seeing their first results, and added harder cases as we found mistakes. Scores also missed some errors that we found only by reading the messages, such as a mention of a reply that never came. Those now have their own checks. Once, "2 January" was saved as 2 February while the story still passed, so code now reads written dates itself. The one good draft that used to be stopped was reworded when we changed what a first message may ask, so that 8/8 is not proof of a better check. Real messages will be harder.

## Try it

You need Python 3 (built and tested on 3.13.5, Windows) and a [Sarvam API key](https://indus.sarvam.ai).

```powershell
git clone https://github.com/kritikas11/peecha.git
cd peecha
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

On macOS or Linux, use `source .venv/bin/activate` and `cp .env.example .env`.

Add your key to `.env`, which git ignores.

**The demo**, with pretend days and pretend companies:

```powershell
python -m app.main --demo --fresh
```

Open http://localhost:8000, choose "Use 15 sample messages", then "Skip until Peecha needs me". Run it without `--demo` for real cases. There, Peecha copies the message and you send it yourself.

**In the terminal:** save this as `message.txt`:

```
IRCTC: Ticket cancel ho gaya hai. Aapka refund Rs. 845 agle 4 din mein aa jayega.
```

```powershell
python -m app.find message.txt --preview             # see what would be sent; sends nothing
python -m app.find message.txt --date 2026-12-25     # find the promise and save a case
python -m app.cases list --today 2026-12-30          # the day after the promised date
python -m app.cases work --today 2026-12-30          # Peecha writes the message
python -m app.cases send 1 --today 2026-12-30        # not received: you approve it, then paste it yourself
python -m app.cases reply 1 reply.txt --today 2026-12-31   # read the answer, saved in reply.txt
python -m app.cases history 1
```

**Tests and evals**

```powershell
python -m pytest              # 218 tests, no key or credits needed
python -m evals.run_promises  # uses Sarvam credits
python -m evals.run_replies   # uses Sarvam credits
python -m evals.run_drafts    # uses Sarvam credits
python -m evals.run_stories   # uses Sarvam credits
```

The app stops itself at 600 credits in total, or 150 in a day. Repeated questions are answered from a saved copy.

## Project layout

```
app/privacy.py          hides personal details
app/sarvam_client.py    every Sarvam call, with cost log and limits
app/agents/             promise finder, reply reader, case agent, fact check
app/orchestrator.py     one pass over all cases: planner, then agent, then you
app/rules/              consumer rules with official sources
app/planner.py          states and dates
app/models.py           cases and their history
app/main.py, app/web/   web page and its server
app/find.py, cases.py   command line
simulator/              the pretend company
evals/, tests/          eval cases, saved scores and unit tests
docs/DESIGN.md          the full design
```

## The vision

Refunds are the first case of a wider problem: **money with a date attached**. The next is free trials that quietly turn into payments. Peecha would remind you before the date, and if you are charged after cancelling, open a refund case with your proof attached.

Some things will not change: Peecha will not contact a company without your approval, and will not ask for a bank login, card number, PIN or OTP.
