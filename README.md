# Peecha

**Peecha remembers the refund a company promised you, and follows up until you get it.**

Other tools start when you complain. Peecha starts the moment a refund is promised. It never needs a bank login, card number, PIN or OTP.

Built for the Sarvam Year-End Hackathon, Track 5: Stop Procrastinating.

> **Status, 26 Dec 2026: work in progress.** The core works from the command line. The agent that writes follow-up messages and the web page come next. See [What works today](#what-works-today).

## The problem

A company says "refund in 3-4 days" and then goes quiet. Remembering the date, checking your account and arguing with a chatbot all fall on you, usually when you are busiest.

## The idea

1. **Forward** the message. Peecha finds the refund promise, even in a pasted batch.
2. **Relax.** It watches the date the company gave.
3. **Check.** On that date it asks one thing: did the money arrive?
4. **Chase.** If not, it writes the follow-up. You approve it before anything is sent.
5. **Read the reply.** It works out whether the answer is a payment, a new date, a request, a refusal or a dodge, then plans the next step.

## What works today

| Part | Status |
|---|---|
| Privacy filter: hides personal details before text leaves the laptop | Working |
| Promise finder: company, amount, date and exact quote | Working |
| Planner: tracks dates and decides when something is due | Working |
| Reply reader: labels a company's reply, with a probability | Working |
| Case history, credit limits and a log of everything sent | Working |
| Case agent: writes follow-ups and suggests when to escalate | Next |
| Fact check on every draft | Next |
| Web page, and a simulated company for testing | Next |
| Screenshots, spoken Hindi updates, free-trial reminders | Planned |
| MCP server, to ask an assistant "which refunds are late?" | Planned |

## Languages

Peecha reads messages in **English, Hindi and Hinglish**. All three are covered by the evals.

## How Sarvam AI is used

| Product | API | Job in Peecha |
|---|---|---|
| **Sarvam 105B** | Chat Completions, strict JSON | Reads messages and pulls out refund promises. Also reads new dates in replies. |
| **Sarvam Prism** | Decisions API | Labels a reply as paid, new date, dodge, needs information or refused |

Planned: **Document AI** for screenshots, **Saaras** for voice input and **Bulbul** for spoken updates.

Prism gives a probability with each label. Below 80%, Peecha asks the user instead of guessing.

## How it works

```
message --> privacy filter --> promise finder --> you confirm --> case saved
              (code)            (Sarvam 105B)                        |
                                                                     v
          reply reader <-- company reply <-- follow-up* <-- planner (code)
         (Sarvam Prism)                    you approve it            ^
               |                                                     |
               +-----------------------------------------------------+
* The agent that writes follow-ups is the next part to be built.
```

**Design choices**

- **The company's own promise is the deadline.** It is hard to deny.
- **Code decides when, AI reads, you decide what is sent.** Dates are too important to leave to a model.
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
| Refund promises found (40 messages, 32 promises) | 32/32 | 32/32 |
| Amount and date correct | 32/32 | 32/32 |
| False alarms | 0 | 0 |
| Reply labels correct | 27/30 | 28/30 |
| New dates read from replies | 4/6 | 6/6 |

Neither wrong label was above the 80% cut-off, so both would have gone to the user.

**Read these with care:** the messages are invented, the sets are small, and we improved the reply reader after seeing its first results. Real messages will be harder.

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

Add your key to `.env`, which git ignores. Then save this as `message.txt`:

```
IRCTC: Ticket cancel ho gaya hai. Aapka refund Rs. 845 agle 4 din mein aa jayega.
```

```powershell
python -m app.find message.txt --preview             # see what would be sent; sends nothing
python -m app.find message.txt --date 2026-12-25     # find the promise and save a case
python -m app.cases list --today 2026-12-29          # jump to the promised date
python -m app.cases no 1 --today 2026-12-29          # the money did not arrive
python -m app.cases reply 1 reply.txt --today 2026-12-30   # read the answer, saved in reply.txt
python -m app.cases history 1
```

**Tests and evals**

```powershell
python -m pytest              # 89 tests, no key or credits needed
python -m evals.run_promises  # uses Sarvam credits
python -m evals.run_replies   # uses Sarvam credits
```

The app stops itself at 600 credits in total, or 150 in a day. Repeated questions are answered from a saved copy.

## Project layout

```
app/privacy.py          hides personal details
app/sarvam_client.py    every Sarvam call, with cost log and limits
app/agents/             promise finder and reply reader
app/planner.py          states and dates
app/models.py           cases and their history
app/find.py, cases.py   command line
evals/, tests/          eval cases, saved scores and unit tests
docs/DESIGN.md          the full design
```

## The vision

Refunds are the first case of a wider problem: **money with a date attached**. The next is free trials that quietly turn into payments. Peecha would remind you before the date, and if you are charged after cancelling, open a refund case with your proof attached.

Some things will not change: Peecha will not contact a company without your approval, and will not ask for a bank login, card number, PIN or OTP.
