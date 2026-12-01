/* Neo ERP order desk: one small page over the lesson 01 API, no build step.
   Colours follow Tradeneo Style Guide 3: blue = a person acts, orange = the agent,
   green / amber / red = verdicts, everything else is ink. */
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const EXAMPLES = [
  "Customer Acme wants 30 units of SKU-1001 and 10 of SKU-2002 by Friday. Can we do it? Draft the order.",
  "Which products will run out in the next two weeks? Suggest reorders.",
  "Bluejay wants 500 units of SKU-4004. Can we fulfil it?",
];
const RUN_STATUS = { running: "", completed: "ok", handed_off: "watch", failed: "breach" };

// Small wrapper around fetch that turns API errors into readable messages.
async function api(path, body) {
  const res = await fetch(path, body
    ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
    : {});
  const data = await res.json().catch(() => null);
  if (!res.ok) throw new Error(data?.message || data?.detail || `The API answered ${res.status}.`);
  return data;
}

const sentence = (t) => { const s = String(t ?? "").replace(/_/g, " "); return s.charAt(0).toUpperCase() + s.slice(1); };
const badge = (text, cls = "") => `<span class="badge ${cls}">${esc(sentence(text))}</span>`;
const actor = (id) => id?.startsWith("agent:")
  ? `<span class="agent-name"><i class="adot"></i>${esc(id.slice(6))}</span>`
  : esc(sentence(id?.replace("user:", "")));

// ---------------------------------------------------------------- 1. ask
$("examples").innerHTML = EXAMPLES.map((e, i) => `<button type="button" data-i="${i}">${esc(e)}</button>`).join("");
$("examples").onclick = (e) => { if (e.target.dataset.i) $("req").value = EXAMPLES[e.target.dataset.i]; };

$("ask").onsubmit = async (e) => {
  e.preventDefault();
  const request = $("req").value.trim();
  if (!request) return $("req").focus();
  $("go").disabled = true;
  $("go").textContent = "The agent is working…";
  try {
    const run = await api("/agent/runs", { request, requested_by: me(), read_only: $("ro").checked });
    showRun(run);
    refresh();
  } catch (err) {
    $("run").innerHTML = `<p class="empty bad">${esc(err.message)}</p>`;
  } finally {
    $("go").disabled = false;
    $("go").textContent = "Ask the order desk";
  }
};

// ---------------------------------------------------------------- 2. the run and its steps
function showRun(run) {
  const r = run.report;
  const L = run.limits || {};
  $("run").innerHTML = `
    <div class="cbody">
      <div class="rowx">${badge(run.status, RUN_STATUS[run.status])}<span class="second">${esc(run.request)}</span></div>
      ${r ? `<div class="agentband"><i class="adot"></i><span>${esc(r.summary)}</span></div>` : ""}
      ${run.handoff_reason ? `<div class="banner watch">Handed to a person: ${esc(run.handoff_reason)}</div>` : ""}
      <p class="second">
        Model calls ${run.model_calls} of ${L.max_model_calls} ·
        tool calls ${run.tool_calls} of ${L.max_tool_calls} ·
        ${run.input_tokens + run.output_tokens} tokens · about $${run.estimated_cost_usd.toFixed(4)}
      </p>
      <p class="second">Allowed: ${(run.scope || []).map((s) => `<span class="tag">${esc(s)}</span>`).join(" ")}</p>
    </div>
    <ol class="steps">${(run.steps || []).map(stepItem).join("")}</ol>`;
}

// Each step is one line in the audit trail. Click it to see exactly what went in and out.
function stepItem(s) {
  const kind = s.kind === "model_call" ? "agent"
    : s.kind === "approval" ? "person"
    : s.status !== "ok" || s.kind === "handoff" ? "held" : "";
  const title = {
    model_call: "The model decided what to do next",
    tool_call: `It called the tool <b>${esc(s.name)}</b>`,
    decision: "It submitted its report",
    handoff: "It handed the job to a person",
    approval: `${actor(s.output?.decided_by)} ${esc(s.output?.decision)} it`,
    error: "Something went wrong",
  }[s.kind] || esc(s.kind);
  const flag = s.status === "ok" ? "" : badge(s.status, "breach");
  return `<li class="${kind}"><details>
    <summary>${title} ${flag}</summary>
    <pre>${esc(JSON.stringify({ input: s.input, output: s.output }, null, 2))}</pre>
  </details></li>`;
}

// ---------------------------------------------------------------- 3. approvals
async function loadApprovals() {
  const pending = await api("/approvals?status=pending");
  $("approvals").innerHTML = pending.length
    ? pending.map((a) => `<div class="row">
        <div class="grow"><b>${esc(a.summary)}</b>
          <div class="second">Drafted by ${actor(a.requested_by)}</div></div>
        <button class="btn primary sm" data-ok="${a.id}">Approve</button>
        <button class="btn danger sm" data-no="${a.id}">Reject</button>
      </div>`).join("")
    : `<p class="empty">Nothing is waiting. The agent can draft, but it never approves its own work.</p>`;
}

$("approvals").onclick = async (e) => {
  const id = e.target.dataset.ok || e.target.dataset.no;
  if (!id) return;
  try {
    const a = await api(`/approvals/${id}/${e.target.dataset.ok ? "approve" : "reject"}`, { decided_by: me() });
    if (a.run_id) showRun(await api(`/agent/runs/${a.run_id}`)); // the decision is now a step in the run
    refresh();
  } catch (err) {
    const row = e.target.closest(".row");
    row.querySelector(".err")?.remove();
    row.querySelector(".grow").insertAdjacentHTML("beforeend", `<div class="err">${esc(err.message)}</div>`);
  }
};

// ---------------------------------------------------------------- 4. stock
async function loadStock() {
  const products = await api("/products");
  $("stock").innerHTML = `<table class="dt"><thead><tr>
      <th>Product</th><th class="r">On hand</th><th class="r">Reorder point</th><th></th>
    </tr></thead><tbody>${products.map((p) => `<tr>
      <td><b>${esc(p.sku)}</b> <span class="second">${esc(p.name)}</span></td>
      <td class="r">${p.on_hand}</td>
      <td class="r">${p.reorder_point}</td>
      <td>${p.on_hand <= p.reorder_point ? badge("Low", "watch") : ""}</td>
    </tr>`).join("")}</tbody></table>`;
}

// ---------------------------------------------------------------- past runs
async function loadRuns() {
  const runs = await api("/agent/runs?limit=10");
  $("runs").innerHTML = runs.length
    ? `<table class="dt"><tbody>${runs.map((r) => `<tr class="link" data-run="${esc(r.id)}">
        <td>${esc(r.request)}</td><td>${badge(r.status, RUN_STATUS[r.status])}</td>
        <td class="r second">${esc(when(r.started_at))}</td>
      </tr>`).join("")}</tbody></table>`
    : `<p class="empty">No runs yet.</p>`;
}

$("runs").onclick = async (e) => {
  const row = e.target.closest("[data-run]");
  if (row) showRun(await api(`/agent/runs/${row.dataset.run}`));
};

// ---------------------------------------------------------------- start
function me() {
  return $("me").value.trim() || "user:anonymous";
}

function when(iso) {
  // The API stores UTC; show it in the browser's time zone.
  const d = new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + "Z");
  return d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function refresh() {
  loadApprovals().catch(() => {});
  loadStock().catch(() => {});
  loadRuns().catch(() => {});
}

api("/health")
  .then((h) => ($("health").innerHTML = `<i class="dot ok"></i>Connected · ${esc(h.llm_provider === "mock" ? "mock model, no API key" : h.model)}`))
  .catch(() => ($("health").innerHTML = `<i class="dot breach"></i>API not reachable`));
refresh();
