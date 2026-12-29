# Peecha

**Peecha: it remembers what you forget.** It remembers the refund a company promised you, and follows up until you get it. It also warns you before a free trial starts charging you.

You do not come to Peecha to complain. You give it the company's message once, on the day the refund is promised, and forget about it. It never needs a bank login, card number, PIN or OTP.

Built for the Sarvam Year-End Hackathon, Track 5: Stop Procrastinating.

**[Watch the demo video](https://youtu.be/TvgbTkgv6jI)** (3 minutes). The companies, dates and messages in it are pretend, its AI answers were saved from earlier runs, and the voiceover is Sarvam Bulbul.

> **Status, 29 Dec 2026: it works.** Refunds and free trials both run from start to finish on the web page, with screenshots and spoken updates. All 319 unit tests passed again today. See [What works today](#what-works-today).

## The problem

A company says "refund in 3-4 days" and then goes quiet. Remembering the date, checking your account and arguing with a chatbot all fall on you, usually when you are busiest.

## The idea

1. **Forward** the message. Peecha finds the refund promise, even in a pasted batch.
2. **Relax.** It watches the date the company gave.
3. **Check.** The day after, it asks one thing: did the money arrive?
4. **Chase.** The follow-up is already written. One tap says "not received, send it".
5. **Read the reply.** It works out whether the answer is a payment, a new date, a request, a refusal or a dodge, then plans the next step.

**Free trials and autopay** work the other way round: Peecha speaks up 3 days before the charge, and again 1 day before. You choose keep or cancel. It shows the steps from the service's own help page, and you cancel it yourself and save the confirmation. If you are charged anyway, that becomes a refund case with your proof, and the same agent chases it.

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
| Free trials and autopay: reminders, cancel steps, proof, wrong charges | Working |
| Screenshots: a picture becomes text that you check first | Working |
| Updates in English, Hindi or Hinglish, as text and speech | Working |
| "What left my laptop": every request sent to Sarvam | Working |

## Languages

Peecha reads messages in **English, Hindi and Hinglish**. All three are covered by the evals. You choose the language of its updates; nothing is assumed. The buttons and the messages to companies are in English.

## How Sarvam AI is used

| Product | API | Job in Peecha |
|---|---|---|
| **Sarvam 105B** | Chat Completions, strict JSON | Reads messages and pulls out refund promises. Also reads new dates in replies. |
| **Sarvam 105B** | Chat Completions, tool calling | Runs the case agent, which decides the next move and writes the message |
| **Sarvam Prism** | Decisions API | Labels a reply as paid, new date, dodge, needs information or refused. Also checks each draft for invented claims and threats |
| **Document AI** | Parse | Turns a screenshot of a message into text |
| **Bulbul v4 Flash** | Text to speech | Speaks an update in your language. Code writes the sentence, so the amount is always right |

Sarvam 105B also finds free trials, and Prism also checks whether a message really confirms a cancellation.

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

**Left out on purpose**

- **Sending by itself.** A message in your name needs your tap.
- **Reading your bank account.** You say whether the money arrived.
- **An MCP server**, which would let an outside AI assistant read your cases. The page already shows what is late, and case details would go to another AI company.

## Privacy

- Phone numbers, emails, UPI IDs, and account, card and order numbers become labels such as `[ORDER_1]` before text is sent. The real values stay on the laptop.
- OTPs, PINs and passwords that the filter recognises are deleted.
- Cases are stored on your laptop. Sarvam is the only AI company Peecha sends anything to.
- All Sarvam calls go through one file, which accepts only filtered text and logs what was sent.
- **Known limit:** names are hidden only after a greeting ("Dear Asha") or when you list them with `--hide`. Use `--preview` to see what would be sent.
- **Screenshots are different:** details in a picture cannot be hidden first, and Sarvam may keep the file for up to 45 days (its docs say 45 days in one place and 8 in another). The page says so before every upload.

## Eval results

Last run on 27 Dec 2026 with real Sarvam calls. Every run is saved in [`evals/results`](evals/results).

| Test | First run | Latest |
|---|---|---|
| Refund promises found (first 40 messages, now 46) | 32/32 | 38/38 |
| Amount and date correct | 32/32 | 38/38 |
| False alarms | 0 | 0 |
| Reply labels correct | 27/30 | 31/33 |
| New dates read from replies | 4/6 | 8/8 |
| Case agent makes a sensible choice (first 15 situations, now 19) | 8/15 | 19/19 |
| Finished messages with no wrong number | 7/7 | 18/18 |
| Bad drafts stopped by the fact check | 8/8 | 13/13 |
| Good drafts allowed by the fact check | 4/4 | 9/9 |
| Full stories against the pretend company (now 7, one with a free trial) | 6/6 | 7/7 |
| Trial messages read correctly (first 20, now 21) | 18/20 | 21/21 |
| Messages where a trial and a refund were mixed up | 0/66 | 0/67 |
| Cancellation messages judged correctly | 11/11 | 11/11 |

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
python -m pytest              # 319 tests, no key or credits needed
python -m evals.run_promises  # uses Sarvam credits
python -m evals.run_replies   # uses Sarvam credits
python -m evals.run_drafts    # uses Sarvam credits
python -m evals.run_stories   # uses Sarvam credits
python -m evals.run_trials    # uses Sarvam credits
```

The app stops itself at 600 credits in total, or 150 in a day. Repeated questions are answered from a saved copy.

## Project layout

```
app/privacy.py          hides personal details
app/sarvam_client.py    every Sarvam call, with cost log and limits
app/agents/             promise and trial finders, reply and proof readers, case agent, fact check
app/orchestrator.py     one pass over all cases: planner, then agent, then you
app/rules/              consumer rules with official sources
app/planner.py          refunds: states and dates
app/trials.py           free trials: states and dates, cancel steps
app/updates.py          updates in your language
app/models.py           cases and their history
app/main.py, app/web/   web page and its server
app/find.py, cases.py   command line
simulator/              the pretend company
evals/, tests/          eval cases, saved scores and unit tests
docs/DESIGN.md          the full design
```

## The vision

Refunds and free trials are two cases of a wider problem: **money with a date attached**. Security deposits, promised cashback and insurance claims look similar: someone gives you a date, and remembering it becomes your job. The same engine could watch those too. None of them is built yet.

Some things will not change: Peecha will not contact a company without your approval, and will not ask for a bank login, card number, PIN or OTP.
