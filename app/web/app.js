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
    due: "Date check", trial: "Their message", reminder: "Reminder", proof: "Your proof", charge: "Charged", arrived: "Money arrived", closed: "Closed", needs_you: "Needs you" };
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

const player = new Audio();
async function hear(item) {
  const response = await fetch(`/api/speak/${item.id}`, { method: "POST", headers: { "X-Peecha": "1" } });
  if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || "I could not play this.");
  URL.revokeObjectURL(player.src);
  player.src = URL.createObjectURL(await response.blob());
  await player.play();
}

// The update in your language. Before you choose one, the plain English line is shown.
function updateLine(item, plain) {
  if (!item.update) return el("p", { textContent: plain });
  return el("div", { class: "update" },
    el("p", { textContent: item.update, lang: state.language === "hi" ? "hi" : "en" }),
    el("button", { class: "quiet", textContent: "Hear it", ariaLabel: `Hear the update about ${item.company}`,
      click: () => busy("Getting the voice…", () => hear(item)) }));
}

function pretend(text, box) {
  return state.demo ? el("button", { class: "quiet", textContent: "Use a pretend message", click: () => { box.value = text; } }) : null;
}

function stepsBox(item) {
  if (!item.steps) {
    return el("div", { class: "message" },
      el("p", { textContent: `I have no confirmed steps for ${item.company}. Look in its account settings, or send its support this:` }),
      el("p", { textContent: `Please cancel my ${item.company} subscription before ${day(item.due)}, and send me a message that confirms it.` }));
  }
  return el("div", { class: "message steps" },
    el("p", { textContent: "How to cancel. Peecha cannot do this for you:" }),
    el("ul", {}, ...item.steps.steps.map((textContent) => el("li", { textContent }))),
    item.steps.note ? el("p", { textContent: item.steps.note }) : null,
    el("p", { class: "to" }, el("a", { href: item.steps.source, target: "_blank", rel: "noreferrer", textContent: "Official help page" }),
      ` · read on ${day(item.steps.checked)}`));
}

function chargedBox(item) {
  const text = el("textarea", { rows: 2, ariaLabel: "The message about the charge" });
  const amount = el("input", { type: "number", min: "0", step: "0.01" });
  const when = el("input", { type: "date", min: item.cancelled_on, max: state.today,
    value: item.due >= item.cancelled_on && item.due <= state.today ? item.due : state.today });
  return el("details", { open: item.state === "check_charge" }, el("summary", { textContent: "They took money anyway" }),
    el("p", { class: "hint", textContent: "Paste the payment message, or type the amount." }), text,
    el("div", { class: "fields" }, el("label", {}, "Amount taken (₹)", amount), el("label", {}, "On this date (please check)", when)),
    el("div", { class: "row" },
      el("button", { class: "strong", textContent: "Open a refund case", click: () => {
        const body = { text: text.value };
        if (amount.value) body.amount = amount.value;
        if (when.value) body.day = when.value;
        return act(item.id, "charged", body, "Opening a refund case…", "I opened a refund case and wrote the first message.");
      } }),
      pretend(`Payment of ${item.amount || "₹499"} to ${item.company} was successful.`, text)));
}

function proofOf(item) {
  return item.proof ? el("details", {}, el("summary", { textContent: "Your proof of cancellation" }),
    el("div", { class: "message", textContent: item.proof })) : null;
}

function trialCard(item, top) {
  const go = (action, message, done) => () => act(item.id, action, {}, message, done);
  const cancelButton = (cls, textContent) => el("button", { class: cls, textContent, click: go("cancel", "Saving…") });
  const keepButton = (textContent) => el("button", { class: "quiet", textContent, click: go("keep", "Saving…") });
  const parts = [top, updateLine(item, `${item.next}${item.due && !item.finished ? ` Charge date: ${day(item.due)}.` : ""}`)];
  if (item.reminder && item.asks_you) parts.push(el("p", { class: "to", textContent: item.reminder }));

  if (item.state === "watching") parts.push(el("div", { class: "row" }, cancelButton("", "Cancel it now"), keepButton("Keep it")));
  if (item.state === "decision_needed") {
    parts.push(el("div", { class: "row" }, cancelButton("strong", "Cancel it"),
      el("button", { textContent: "Keep it", click: go("keep", "Saving…") })));
  }
  if (item.state === "keeping") parts.push(cancelButton("quiet", "Cancel it after all"));
  if (item.state === "cancelling") {
    const proof = el("textarea", { rows: 2, ariaLabel: "The message that confirms the cancellation" });
    parts.push(stepsBox(item),
      el("p", { textContent: "Then paste the message that confirms it. It is your proof if they still charge you." }), proof,
      el("div", { class: "row" },
        el("button", { class: "strong", textContent: "Save as proof",
          click: () => act(item.id, "proof", { text: proof.value }, "Reading the message…", "Saved. You have proof now.") }),
        pretend(`Your ${item.company} subscription has been cancelled. It will not renew.`, proof),
        el("button", { class: "quiet", textContent: "I cancelled it, but have no message", click: go("no_proof", "Saving…") }),
        keepButton("Keep it after all")));
  }
  if (item.state === "check_charge") {
    parts.push(el("button", { class: "strong", textContent: "No money was taken", click: go("not_charged", "Saving…", "Great. This case is finished.") }));
  }
  if (["cancelled", "check_charge", "safe"].includes(item.state)) parts.push(chargedBox(item));
  return el("article", { class: item.asks_you ? "card urgent" : "card" }, ...parts, proofOf(item), historyOf(item));
}

function card(item) {
  const top = el("div", { class: "top" }, el("h3", { textContent: item.company || "Unknown company" }),
    el("span", { class: "amount", textContent: item.amount || "Amount unknown" }));
  const bank = item.money_in && !["recovered", "closed"].includes(item.state)
    ? el("p", { class: "bank", textContent: `Pretend bank: ${item.amount} from ${item.company} has arrived.` }) : null;
  const finished = item.finished;
  if (item.kind === "trial") return trialCard(item, top);

  if (item.state === "waiting_approval") {
    const change = el("textarea", { rows: 2, ariaLabel: "What should change" });
    return el("article", { class: "card urgent" }, top,
      updateLine(item, item.due && !item.says_paid ? `They promised it by ${day(item.due)}. Did it arrive?` : "Did it arrive?"),
      item.wrong_charge ? el("p", { class: "to",
        textContent: `You cancelled on ${day(item.cancelled_on)}. They charged you on ${day(item.charged_on)}.` }) : null, bank,
      el("p", { class: "to", textContent: `Ready to send to ${item.to}${item.to_helpline ? " (you file it yourself)" : ""}:` }),
      el("div", { class: "message", textContent: item.message }),
      proofOf(item),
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
    return el("article", { class: "card urgent" }, top, updateLine(item, item.next), bank, el("p", { textContent: item.question }), questionBox(item), historyOf(item));
  }
  return el("article", { class: "card" }, top,
    updateLine(item, item.next + (item.check_on && !finished ? ` Next check: ${day(item.check_on)}.` : "")),
    bank,
    finished ? null : el("div", { class: "row" },
      el("button", { textContent: "Money came", click: () => act(item.id, "paid", {}, "Saving…", "Great. This case is finished.") }),
      el("button", { class: "quiet", textContent: "Close this case", click: () => act(item.id, "close", {}, "Closing…") })),
    finished || state.demo ? null : replyBox(item), historyOf(item));
}

function chooseLanguage(language) {
  return busy("", async () => { draw(await call("/api/language", { language })); });
}

function draw(next) {
  state = next;
  $("date").textContent = (state.demo ? "Pretend date: " : "") + day(state.today);
  $("demo").hidden = $("sample").hidden = !state.demo;
  $("names").value = state.names.join(", ");
  const languages = Object.entries(state.languages);
  $("ask-language").hidden = Boolean(state.language);
  $("language-label").hidden = !state.language;
  $("language-buttons").replaceChildren(...languages.map(([value, textContent]) =>
    el("button", { textContent, click: () => chooseLanguage(value) })));
  $("language").replaceChildren(...languages.map(([value, textContent]) => el("option", { value, textContent })));
  $("language").value = state.language;
  $("credits").textContent =
    `Sarvam credits used: ${state.credits.used} of ${state.credits.limit}. Peecha stops by itself at the limit. It never asks for a bank login, card number, PIN or OTP.`;
  const groups = { needs: [], watching: [], done: [] };
  for (const item of state.cases) {
    if (item.asks_you) groups.needs.push(item);
    else if (item.finished) groups.done.push(item);
    else groups.watching.push(item);
  }
  for (const [name, items] of Object.entries(groups)) {
    $(name).hidden = !items.length;
    $(`${name}-list`).replaceChildren(...items.map(card));
  }
}

function foundCard(promise, kind = "refund") {
  const trial = kind === "trial";
  const company = el("input", { value: promise.company, maxLength: 80 });
  const amount = el("input", { type: "number", min: "0", step: "0.01", value: promise.amount || "" });
  const due = el("input", { type: "date", value: promise.due || "" });
  const acts = el("select", {}, ...Object.entries(state.personalities).map(([value, textContent]) => el("option", { value, textContent })));
  if (state.demo) acts.value = { Amazon: "polite", IRCTC: "bot_loop" }[promise.company] || "dodger";
  const node = el("article", { class: "card" },
    el("p", { class: "to", textContent: trial ? "Free trial or automatic payment" : "Refund promise" }),
    el("p", { class: "quote", textContent: promise.quote }),
    ...promise.to_check.map((textContent) => el("p", { textContent })),
    el("div", { class: "fields" },
      el("label", {}, "Company", company), el("label", {}, "Amount (₹)", amount), el("label", {}, trial ? "Charges on" : "Promised by", due),
      state.demo ? el("label", {}, "How the pretend company acts", acts) : null),
    el("div", { class: "row" },
      el("button", { class: "strong", textContent: "Watch this", click: () => busy("Saving…", async () => {
        if (!company.value.trim()) throw new Error("Which company is this?");
        const body = { company: company.value, quote: promise.quote, says_paid: Boolean(promise.says_paid), kind };
        if (amount.value) body.amount = amount.value;
        if (due.value) body.due = due.value;
        if (state.demo) body.personality = acts.value;
        draw(await call("/api/cases", body));
        node.remove();
        return `Watching ${company.value}. You can forget about it now.`;
      }) }),
      el("button", { class: "quiet", textContent: "Not this one", click: () => node.remove() })));
  return node;
}

$("find").addEventListener("click", () => busy("Reading your messages…", async () => {
  if (!$("text").value.trim()) throw new Error("Paste a message first.");
  const { promises, trials } = await call("/api/find", { text: $("text").value });
  $("found").replaceChildren(...promises.map((item) => foundCard(item)), ...trials.map((item) => foundCard(item, "trial")));
  if (!promises.length && !trials.length) return "No refund promises or free trials in these messages.";
  $("text").value = "";
  $("preview-text").hidden = true;
  const count = (number, one, many) => (number ? `${number} ${number === 1 ? one : many}` : "");
  const found = [count(promises.length, "refund promise", "refund promises"), count(trials.length, "free trial or autopay", "free trials or autopays")];
  return `Found ${found.filter(Boolean).join(" and ")}. Check each one below.`;
}));
$("preview").addEventListener("click", () => busy("", async () => {
  if (!$("text").value.trim()) throw new Error("Paste a message first.");
  $("preview-text").textContent = (await call("/api/preview", { text: $("text").value })).text;
  $("preview-text").hidden = false;
}));
$("sample").addEventListener("click", () => busy("", async () => { $("text").value = (await call("/api/sample")).text; }));
$("read-picture").addEventListener("click", () => busy("Reading the picture. This can take a minute…", async () => {
  const [picture] = $("picture").files;
  if (!picture) throw new Error("Choose a picture first.");
  const response = await fetch("/api/screenshot", { method: "POST", headers: { "X-Peecha": "1" }, body: picture });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "I could not read this picture.");
  $("text").value = [$("text").value.trim(), data.text].filter(Boolean).join("\n\n");
  $("picture").value = "";
  return "This is what I read. Check it, then press Find promises.";
}));
$("language").addEventListener("change", () => chooseLanguage($("language").value));
$("save-names").addEventListener("click", () => busy("", async () => {
  draw(await call("/api/names", { names: $("names").value.split(",") }));
  return "Saved.";
}));
$("skip-one").addEventListener("click", () => busy("A day passes…", async () => { draw(await call("/api/skip", { days: 1 })); }));
$("skip-next").addEventListener("click", () => busy("Days pass…", async () => {
  if (!state.cases.some((item) => !item.finished)) throw new Error("Add something to watch first.");
  draw(await call("/api/skip", { until_needed: true }));
}));
busy("", async () => draw(await call("/api/state")));
