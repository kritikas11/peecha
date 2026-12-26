"use strict";
// Everything is added as text, never as HTML.
const WHY = {
  find_promises: "Look for refund promises", find_trials: "Look for free trials", read_reply: "Understand a company's reply",
  case_agent: "Write a message", fact_check: "Check a message", read_proof: "Check a cancellation message",
  speak: "Speak an update", read_screenshot: "Read a screenshot",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

// The case agent sends a conversation. Show its words, not its brackets.
function readable(sent) {
  try {
    const steps = JSON.parse(sent);
    if (!Array.isArray(steps)) return sent;
    return steps.map((step) => step.content || (step.tool_calls || []).map((call) =>
      `(The AI chose: ${call.function.name} ${call.function.arguments})`).join("\n")).join("\n\n");
  } catch {
    return sent;
  }
}

async function show() {
  const response = await fetch("/api/left");
  if (!response.ok) throw new Error();
  const { calls } = await response.json();
  document.getElementById("summary").textContent = calls.length ? `Showing the latest ${calls.length} requests.` : "Nothing has been sent yet.";
  document.getElementById("calls").replaceChildren(...calls.map((call) => {
    const card = el("article", "card");
    const meta = el("div", "sent-meta");
    meta.append(el("span", "", new Date(call.time).toLocaleString("en-IN")),
      el("span", "", `${call.model} · ₹${call.cost.toFixed(3)} · ${call.status}`));
    const details = el("details");
    details.append(el("summary", "", "Show exactly what was sent"), el("pre", "", readable(call.sent)));
    card.append(el("h3", "", WHY[call.purpose] || call.purpose), meta, details);
    return card;
  }));
}

show().catch(() => { document.getElementById("summary").textContent = "I could not load the list. Is Peecha running?"; });
