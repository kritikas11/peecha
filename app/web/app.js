"use strict";
// Text from messages and companies is always added as text, never as HTML.
const $ = (id) => document.getElementById(id);
let state = null;

function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "class") node.className = value;
    else if (key === "click") node.addEventListener("click", value);
    else node[key] = value;
  }
  node.append(...children.filter((child) => child !== null && child !== ""));
  return node;
}

const day = (iso) =>
  new Date(iso + "T00:00:00").toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" });

function notice(text, bad = false) {
  $("notice").textContent = text;
  $("notice").className = bad ? "notice bad" : "notice";
  $("notice").hidden = !text;
}

async function call(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Peecha": "1" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(typeof data.error === "string" ? data.error : "Please check what you typed and try again.");
  }
  return data;
}

// Runs one action, with every button locked so nothing is sent twice.
async function busy(message, action) {
  document.querySelectorAll("button").forEach((button) => (button.disabled = true));
  notice(message);
  try {
    notice((await action()) || "");
  } catch (error) {
    notice(error instanceof TypeError ? "Peecha is not running. Start it again in the terminal." : error.message, true);
    try { draw(await call("/api/state")); } catch { /* the message above already explains it */ }
  } finally {
    document.querySelectorAll("button").forEach((button) => (button.disabled = false));
  }
}

const act = (id, action, body, message, done) =>
  busy(message, async () => { draw(await call(`/api/cases/${id}/${action}`, body)); return done; });

async function approve(item) {
  let done = `Sent to the pretend ${item.company}. Skip a day to see the answer.`;
  if (!state.demo) {
    try {
      await navigator.clipboard.writeText(item.message);
      done = item.to_helpline
        ? "Copied. Now file it yourself at consumerhelpline.gov.in."
        : `Copied. Now paste it into ${item.company}'s chat or email. Peecha is watching for an answer.`;
    } catch {
      return notice("I could not copy the message. Select it and copy it yourself, then try again.", true);
    }
  }
  await act(item.id, "send", {}, "Saving…", done);
}

function historyOf(item) {
  const names = { promise: "They promised", reply: "They replied", sent: "You sent", "you said": "You said", peecha: "Peecha",
    due: "Date check", arrived: "Money arrived", closed: "Closed", needs_you: "Needs you" };
  return el("details", {}, el("summary", { textContent: "What happened so far" }),
    el("ol", {}, ...item.history.map((event) =>
      el("li", {}, el("span", { class: "when", textContent: `${day(event.day)} · ${names[event.kind] || event.kind}` }), event.note))));
}

function replyBox(item) {
  const box = el("textarea", { rows: 3, ariaLabel: `Reply from ${item.company}` });
  return el("details", {}, el("summary", { textContent: `Paste a reply from ${item.company} about ${item.amount || "this refund"}` }),
    box, el("button", { textContent: "Read this reply",
      click: () => act(item.id, "reply", { text: box.value }, "Reading the reply…") }));
}

function questionBox(item) {
  const text = el("textarea", { rows: 2, ariaLabel: "Your answer" });
  const amount = el("input", { type: "number", min: "0", step: "0.01" });
  const when = el("input", { type: "date", min: state.today });
  const send = () => {
    if (item.needs_date && when.value) return act(item.id, "date", { day: when.value }, "Saving…");
    const body = { text: text.value };
    if (amount.value) body.amount = amount.value;
    return act(item.id, "answer", body, "Peecha is writing the message…");
  };
  return el("div", {},
    el("div", { class: "fields" },
      item.amount ? null : el("label", {}, "Refund amount (₹)", amount),
      item.needs_date ? el("label", {}, "Check on this date", when) : null),
    text,
    el("div", { class: "row" },
      el("button", { class: "strong", textContent: "Answer", click: send }),
      el("button", { textContent: "Money came", click: () => act(item.id, "paid", {}, "Saving…", "Great. This case is finished.") }),
      el("button", { class: "quiet", textContent: "Close this case", click: () => act(item.id, "close", {}, "Closing…") })));
}

function card(item) {
  const top = el("div", { class: "top" }, el("h3", { textContent: item.company || "Unknown company" }),
    el("span", { class: "amount", textContent: item.amount || "Amount unknown" }));
  const bank = item.money_in && !["recovered", "closed"].includes(item.state)
    ? el("p", { class: "bank", textContent: `Pretend bank: ${item.amount} from ${item.company} has arrived.` }) : null;
  const finished = ["recovered", "closed"].includes(item.state);

  if (item.state === "waiting_approval") {
    const change = el("textarea", { rows: 2, ariaLabel: "What should change" });
    return el("article", { class: "card urgent" }, top,
      el("p", { textContent: item.due && !item.says_paid ? `They promised it by ${day(item.due)}. Did it arrive?` : "Did it arrive?" }), bank,
      el("p", { class: "to", textContent: `Ready to send to ${item.to}${item.to_helpline ? " (you file it yourself)" : ""}:` }),
      el("div", { class: "message", textContent: item.message }),
      item.rule_source ? el("p", { class: "to" }, el("a", { href: item.rule_source, target: "_blank", rel: "noreferrer",
        textContent: "Official source for this rule" })) : null,
      el("div", { class: "row" },
        el("button", { class: "strong", textContent: state.demo ? "Not received, send it" : "Not received, copy message to send",
          click: () => approve(item) }),
        el("button", { textContent: "Money came", click: () => act(item.id, "paid", {}, "Saving…", "Great. This case is finished.") })),
      el("details", {}, el("summary", { textContent: "Ask for a different message" }), change,
        el("button", { textContent: "Write it again",
          click: () => act(item.id, "answer", { text: change.value }, "Peecha is writing the message…") })),
      state.demo ? null : replyBox(item), historyOf(item));
  }
  if (item.state === "needs_you") {
    return el("article", { class: "card urgent" }, top, bank, el("p", { textContent: item.question }), questionBox(item), historyOf(item));
  }
  return el("article", { class: "card" }, top,
    el("p", { class: "status", textContent: item.next + (item.check_on && !finished ? ` Next check: ${day(item.check_on)}.` : "") }),
    bank,
    finished ? null : el("div", { class: "row" },
      el("button", { textContent: "Money came", click: () => act(item.id, "paid", {}, "Saving…", "Great. This case is finished.") }),
      el("button", { class: "quiet", textContent: "Close this case", click: () => act(item.id, "close", {}, "Closing…") })),
    finished || state.demo ? null : replyBox(item), historyOf(item));
}

function draw(next) {
  state = next;
  $("date").textContent = (state.demo ? "Pretend date: " : "") + day(state.today);
  $("demo").hidden = $("sample").hidden = !state.demo;
  $("names").value = state.names.join(", ");
  $("credits").textContent =
    `Sarvam credits used: ${state.credits.used} of ${state.credits.limit}. Peecha stops by itself at the limit. It never asks for a bank login, card number, PIN or OTP.`;
  const groups = { needs: [], watching: [], done: [] };
  for (const item of state.cases) {
    if (["waiting_approval", "needs_you"].includes(item.state)) groups.needs.push(item);
    else if (["recovered", "closed"].includes(item.state)) groups.done.push(item);
    else groups.watching.push(item);
  }
  for (const [name, items] of Object.entries(groups)) {
    $(name).hidden = !items.length;
    $(`${name}-list`).replaceChildren(...items.map(card));
  }
}

function foundCard(promise) {
  const company = el("input", { value: promise.company, maxLength: 80 });
  const amount = el("input", { type: "number", min: "0", step: "0.01", value: promise.amount || "" });
  const due = el("input", { type: "date", value: promise.due || "" });
  const kind = el("select", {}, ...Object.entries(state.personalities).map(([value, textContent]) => el("option", { value, textContent })));
  if (state.demo) kind.value = { Amazon: "polite", IRCTC: "bot_loop" }[promise.company] || "dodger";
  const node = el("article", { class: "card" },
    el("p", { class: "quote", textContent: promise.quote }),
    ...promise.to_check.map((textContent) => el("p", { textContent })),
    el("div", { class: "fields" },
      el("label", {}, "Company", company), el("label", {}, "Amount (₹)", amount), el("label", {}, "Promised by", due),
      state.demo ? el("label", {}, "How the pretend company acts", kind) : null),
    el("div", { class: "row" },
      el("button", { class: "strong", textContent: "Watch this", click: () => busy("Saving…", async () => {
        if (!company.value.trim()) throw new Error("Which company is this?");
        const body = { company: company.value, quote: promise.quote, says_paid: promise.says_paid };
        if (amount.value) body.amount = amount.value;
        if (due.value) body.due = due.value;
        if (state.demo) body.personality = kind.value;
        draw(await call("/api/cases", body));
        node.remove();
        return `Watching ${company.value}. You can forget about it now.`;
      }) }),
      el("button", { class: "quiet", textContent: "Not this one", click: () => node.remove() })));
  return node;
}

$("find").addEventListener("click", () => busy("Reading your messages…", async () => {
  if (!$("text").value.trim()) throw new Error("Paste a message first.");
  const { promises } = await call("/api/find", { text: $("text").value });
  $("found").replaceChildren(...promises.map(foundCard));
  if (!promises.length) return "No refund promises in these messages.";
  $("text").value = "";
  $("preview-text").hidden = true;
  return `Found ${promises.length} refund ${promises.length === 1 ? "promise" : "promises"}. Check each one below.`;
}));
$("preview").addEventListener("click", () => busy("", async () => {
  if (!$("text").value.trim()) throw new Error("Paste a message first.");
  $("preview-text").textContent = (await call("/api/preview", { text: $("text").value })).text;
  $("preview-text").hidden = false;
}));
$("sample").addEventListener("click", () => busy("", async () => { $("text").value = (await call("/api/sample")).text; }));
$("save-names").addEventListener("click", () => busy("", async () => {
  draw(await call("/api/names", { names: $("names").value.split(",") }));
  return "Saved.";
}));
$("skip-one").addEventListener("click", () => busy("A day passes…", async () => { draw(await call("/api/skip", { days: 1 })); }));
$("skip-next").addEventListener("click", () => busy("Days pass…", async () => {
  if (!state.cases.some((item) => !["recovered", "closed"].includes(item.state))) throw new Error("Add a refund to watch first.");
  draw(await call("/api/skip", { until_needed: true }));
}));
busy("", async () => draw(await call("/api/state")));
