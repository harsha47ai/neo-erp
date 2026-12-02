/* Neo ERP order desk: one small page over the Neo ERP API, no build step.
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
      <p class="second">Answered by ${modelLabel(run.provider, run.model)}</p>
      <p class="second">Allowed: ${(run.scope || []).map((s) => `<span class="tag">${esc(s)}</span>`).join(" ")}</p>
    </div>
    <ol class="steps">${(run.steps || []).map(stepItem).join("")}</ol>`;
}

// Each step is one line in the audit trail. Tool calls show what went in and what came out.
const OFFLINE = new Set(["mock", "scripted"]);
const modelLabel = (provider, model) => OFFLINE.has(provider)
  ? `<b>${esc(model)}</b> ${badge("offline mock", "watch")}`
  : provider === "mcp" ? `<b>${esc(model)}</b> ${badge("MCP client", "")}`
  : `<b>${esc(model)}</b> <span class="second">via ${esc(provider)}</span> ${badge("live model", "ok")}`;
const json = (v) => `<pre>${esc(JSON.stringify(v, null, 2))}</pre>`;

function stepItem(s) {
  const kind = s.kind === "model_call" ? "agent"
    : s.kind === "approval" ? "person"
    : s.status !== "ok" || s.kind === "handoff" ? "held" : "";
  const title = {
    model_call: `The model <b>${esc(s.name)}</b> decided what to do next`,
    tool_call: `It called the tool <b>${esc(s.name)}</b>`,
    decision: "It submitted its report",
    handoff: "It handed the job to a person",
    approval: `${actor(s.output?.decided_by)} ${esc(s.output?.decision)} it`,
    error: "Something went wrong",
  }[s.kind] || esc(s.kind);
  const flag = s.status === "ok" ? "" : badge(s.status, "breach");
  const meta = [s.duration_ms ? `${s.duration_ms} ms` : "",
    s.input_tokens || s.output_tokens ? `${s.input_tokens} in / ${s.output_tokens} out tokens` : ""].filter(Boolean).join(" · ");
  let body;
  if (s.kind === "tool_call" || s.kind === "decision") {
    body = `<div class="io"><span class="lbl">Input</span>${json(s.input)}</div>
            <div class="io"><span class="lbl">Output</span>${json(s.output)}</div>`;
  } else if (s.kind === "model_call") {
    const o = s.output || {};
    body = `${o.text ? `<div class="io"><span class="lbl">It said</span><pre>${esc(o.text)}</pre></div>` : ""}
            <div class="io"><span class="lbl">Tools it asked for</span>${json(o.tool_calls || [])}</div>`;
  } else {
    body = json({ input: s.input, output: s.output });
  }
  return `<li class="${kind}"><details ${s.kind === "tool_call" ? "open" : ""}>
    <summary>${title} ${flag} ${meta ? `<span class="second">${esc(meta)}</span>` : ""}</summary>
    ${body}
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

// ---------------------------------------------------------------- tables from the sidebar
// Each table is one API call and a list of columns: [heading, how to show a row, "r" right-aligns, "w" lets text wrap].
const money = (cents) => "$" + (cents / 100).toFixed(2);
const TABLES = {
  partners: {
    title: "Customers and suppliers",
    intro: "Everyone the company trades with, in one list. A partner can be a customer, a supplier, or both.",
    path: "/platform/partners?limit=200",
    columns: [
      ["Code", (p) => `<b>${esc(p.code)}</b>`],
      ["Name", (p) => esc(p.name)],
      ["Role", (p) => [p.is_customer && badge("customer"), p.is_supplier && badge("supplier")].filter(Boolean).join(" ")],
      ["Country", (p) => esc(p.country) || "—"],
      ["Currency", (p) => esc(p.currency)],
      ["Terms", (p) => `${p.payment_terms_days} days`, "r"],
      ["Credit limit", (p) => (p.credit_limit == null ? "—" : esc(p.credit_limit)), "r"],
    ],
  },
  users: {
    title: "Users and roles",
    intro: "People who can sign in and the roles that decide what they may do. Agents are not users; their permissions are under Agents.",
    path: "/platform/users",
    columns: [
      ["Name", (u) => `<b>${esc(u.name)}</b>`],
      ["Email", (u) => esc(u.email)],
      ["Roles", (u) => u.roles.map((r) => badge(r)).join(" ")],
      ["Active", (u) => (u.is_active ? badge("active", "ok") : badge("inactive"))],
      ["Last sign-in", (u) => (u.last_login_at ? esc(when(u.last_login_at)) : "—"), "r"],
    ],
  },
  audit: {
    title: "Audit log",
    intro: "Every change made by a person or an agent, newest first. Entries can never be edited or deleted.",
    path: "/audit-log?limit=200",
    columns: [
      ["When", (e) => esc(when(e.occurred_at))],
      ["Who", (e) => (e.actor_type === "agent" ? actor("agent:" + e.actor_id) : esc(e.actor_id))],
      ["Action", (e) => `<b>${esc(e.action)}</b>`],
      ["Record", (e) => `${esc(e.entity_type)} ${esc(e.entity_id)}`],
      ["Reason", (e) => esc(e.reason) || "—", "w"],
    ],
  },
  products: {
    title: "Products and stock",
    intro: "Every product, how many are on hand, and when it should be reordered.",
    path: "/products",
    columns: [
      ["SKU", (p) => `<b>${esc(p.sku)}</b>`],
      ["Name", (p) => esc(p.name)],
      ["Price", (p) => money(p.unit_price_cents), "r"],
      ["On hand", (p) => p.on_hand, "r"],
      ["Reorder point", (p) => p.reorder_point, "r"],
      ["Reorder qty", (p) => p.reorder_qty, "r"],
      ["Lead time", (p) => `${p.lead_time_days} days`, "r"],
      ["", (p) => (p.on_hand <= p.reorder_point ? badge("Low", "watch") : "")],
    ],
  },
  customers: {
    title: "Customers",
    intro: "The customers the agent can draft orders for.",
    path: "/customers",
    columns: [
      ["Code", (c) => `<b>${esc(c.code)}</b>`],
      ["Name", (c) => esc(c.name)],
    ],
  },
  orders: {
    title: "Sales orders",
    intro: "Drafts come from the agent or a person. A draft only takes stock once a person confirms it.",
    path: "/sales-orders",
    columns: [
      ["Order", (o) => `<b>${esc(o.reference)}</b>`],
      ["Customer", (o) => esc(o.customer.name)],
      ["Items", (o) => o.lines.map((l) => `${l.quantity} × ${esc(l.sku)}`).join(", "), "w"],
      ["Total", (o) => money(o.total_cents), "r"],
      ["Created by", (o) => actor(o.created_by)],
      ["Status", (o) => badge(o.status, { confirmed: "ok" }[o.status])],
    ],
  },
  approvals: {
    title: "Approvals",
    intro: "Every approval the agent asked for, and who decided it. Decide waiting ones under “Waiting for a person”.",
    path: "/approvals",
    columns: [
      ["#", (a) => a.id, "r"],
      ["Request", (a) => esc(a.summary), "w"],
      ["Asked by", (a) => actor(a.requested_by)],
      ["Status", (a) => badge(a.status === "pending" ? "waiting" : a.status, { pending: "watch", approved: "ok" }[a.status])],
      ["Decided by", (a) => actor(a.decided_by) || "—"],
      ["Note", (a) => esc(a.decision_note) || "—", "w"],
    ],
  },
  runs: {
    title: "Agent runs",
    intro: "Every request to the agent, what it cost, and how it ended. Click a run to see its steps.",
    path: "/agent/runs?limit=100",
    link: (r) => r.id,
    columns: [
      ["Request", (r) => esc(r.request), "w"],
      ["Asked by", (r) => actor(r.requested_by)],
      ["Status", (r) => badge(r.status, RUN_STATUS[r.status])],
      ["Tool calls", (r) => r.tool_calls, "r"],
      ["Tokens", (r) => r.input_tokens + r.output_tokens, "r"],
      ["Cost", (r) => "$" + r.estimated_cost_usd.toFixed(4), "r"],
      ["Started", (r) => esc(when(r.started_at)), "r"],
    ],
  },
};

// ---------------------------------------------------------------- agents and API pages
const ACCESS = {
  read_only: ["Read only", "ok"],
  draft_needs_approval: ["Drafts, a person approves", "watch"],
  finish: ["Ends the run", ""],
};

const PAGES = {
  launcher: {
    title: "All products",
    intro: "Every Neo ERP product. Each one runs in its own container or all together here in the Command Centre.",
    async render() {
      const products = await api("/platform/products");
      return `<div class="launch">${products.map((p) => `
        <div class="card"><div class="cbody">
          <div><b>${esc(p.name)}</b> ${p.status === "available" ? badge("available", "ok") : badge("planned")}</div>
          <p class="second">${esc(p.summary)}</p>
          <p class="second">Schema <code>${esc(p.schema)}</code>${p.depends_on.length ? ` · builds on ${p.depends_on.map(esc).join(", ")}` : ""}</p>
        </div></div>`).join("")}</div>`;
    },
  },
  agents: {
    title: "Agents and permissions",
    intro: "Each agent, the model it runs on, the tools it can call and what each tool is allowed to do. "
      + "Open a tool to see its definition exactly as the model receives it.",
    async render() {
      const agents = await api("/agent/agents");
      return agents.map((a) => `
        <div class="card"><div class="cbody">
          <div class="rowx"><span class="agent-name"><i class="adot"></i><b>${esc(a.title)}</b></span>
            <span class="tag">${esc(a.identity)}</span></div>
          <p class="second">${esc(a.description)}</p>
          <p>Model: ${modelLabel(a.provider, a.model)}</p>
          <p class="second">Can read: ${a.read_permissions.map((p) => `<span class="tag">${esc(p)}</span>`).join(" ")}</p>
          <p class="second">Can draft (a person approves): ${a.write_permissions.map((p) => `<span class="tag">${esc(p)}</span>`).join(" ")}</p>
          <p class="second">Only a person can: ${a.human_only.map((h) => `<span class="tag" title="${esc(h.permission)}">${esc(h.action)}</span>`).join(" ")}</p>
          ${a.kind === "mcp" ? `
          <p class="second">Limits per session: ${a.limits.max_tool_calls} tool calls · start it with <span class="mono">${esc(a.connect)}</span>
            (the README shows how to connect Claude Desktop and Claude Code)</p>
          <p class="second">Narrow it with environment variables: ` : `
          <p class="second">Limits per run: ${a.limits.max_model_calls} model calls · ${a.limits.max_tool_calls} tool calls ·
            ${a.limits.max_tokens} tokens · $${a.limits.max_cost_usd.toFixed(2)} · ${a.limits.timeout_seconds}s</p>
          <p class="second">Narrow a run: `}${a.run_options.map((o) => `<span class="tag">${esc(o.option)}</span> ${esc(o.effect)}`).join(" ")}</p>
        </div>
        <div class="tools">${a.tools.map((t) => `<div class="tool">
          <div class="rowx"><b class="mono">${esc(t.name)}</b>${badge(...ACCESS[t.access])}<span class="tag">${esc(t.permission)}</span></div>
          <p class="second">${esc(t.description)}</p>
          <p class="second">Calls <span class="mono">${esc(t.service)}</span>${t.http ? ` · same data for people at <span class="mono">${esc(t.http)}</span>` : ""}</p>
          <details class="def"><summary>Definition the model sees</summary>
            ${json({ name: t.name, description: t.description, input_schema: t.input_schema })}</details>
        </div>`).join("")}</div></div>`).join("");
    },
  },
  api: {
    title: "API",
    intro: "Every HTTP endpoint the app serves, from its OpenAPI definition. Open one to see its parameters, body and responses.",
    async render() {
      const spec = await api("/openapi.json");
      const resolve = (node) => {
        if (Array.isArray(node)) return node.map(resolve);
        if (node && typeof node === "object") {
          if (node.$ref) return resolve(spec.components.schemas[node.$ref.split("/").pop()]);
          return Object.fromEntries(Object.entries(node).map(([k, v]) => [k, resolve(v)]));
        }
        return node;
      };
      const rows = [];
      for (const [path, ops] of Object.entries(spec.paths)) {
        for (const [method, op] of Object.entries(ops)) {
          const def = resolve({
            parameters: op.parameters, request_body: op.requestBody?.content?.["application/json"]?.schema,
            responses: Object.fromEntries(Object.entries(op.responses || {}).map(([code, r]) => [code, r.content?.["application/json"]?.schema || r.description])),
          });
          rows.push(`<tr><td><span class="badge">${esc(method.toUpperCase())}</span></td>
            <td><b class="mono">${esc(path)}</b></td>
            <td class="w">${esc(op.summary || "")}${op.description ? `<div class="second">${esc(op.description)}</div>` : ""}
              <details class="def"><summary>Definition</summary>${json(def)}</details></td>
            <td>${(op.tags || []).map((t) => `<span class="tag">${esc(t)}</span>`).join(" ")}</td></tr>`);
        }
      }
      return `<p class="second">Try them out in the <a href="/docs" target="_blank" rel="noopener">interactive API docs</a>.</p>
        <div class="card scroll"><table class="dt"><thead><tr><th>Method</th><th>Path</th><th>What it does</th><th>Area</th></tr></thead>
        <tbody>${rows.join("")}</tbody></table></div>`;
    },
  },
};

async function showPage(name) {
  const pg = PAGES[name];
  $("p-title").textContent = pg.title;
  $("p-intro").textContent = pg.intro;
  $("p-body").innerHTML = `<p class="empty">Loading…</p>`;
  $("p-body").innerHTML = await pg.render();
}

async function showTable(name) {
  const t = TABLES[name];
  $("t-title").textContent = t.title;
  $("t-intro").textContent = t.intro;
  const rows = await api(t.path);
  const cell = (c, row) => `<td class="${c[2] || ""}">${c[1](row)}</td>`;
  $("t-body").innerHTML = rows.length
    ? `<table class="dt"><thead><tr>${t.columns.map((c) => `<th class="${c[2] || ""}">${c[0]}</th>`).join("")}</tr></thead>
       <tbody>${rows.map((row) => `<tr ${t.link ? `class="link" data-run="${esc(t.link(row))}"` : ""}>${t.columns.map((c) => cell(c, row)).join("")}</tr>`).join("")}</tbody></table>`
    : `<p class="empty">Nothing here yet. Ask the agent something on the right.</p>`;
}

// Clicking a run in the table shows its steps in the agent panel.
$("t-body").onclick = async (e) => {
  const row = e.target.closest("[data-run]");
  if (!row) return;
  showRun(await api(`/agent/runs/${row.dataset.run}`));
  $("run").scrollIntoView({ block: "nearest" });
};

// The sidebar links set the address (#products, #orders ...); this shows the matching view.
async function route() {
  let name = location.hash.slice(1) || "home";
  const isTable = name in TABLES;
  const isPage = name in PAGES;
  if (!isTable && !isPage) name = "home";
  $("view-home").hidden = isTable || isPage;
  $("view-table").hidden = !isTable;
  $("view-page").hidden = !isPage;
  document.querySelectorAll(".side a").forEach((a) => a.classList.toggle("on", a.getAttribute("href") === "#" + name));
  $("side").classList.remove("open");
  if (isTable) await showTable(name).catch((err) => ($("t-body").innerHTML = `<p class="empty bad">${esc(err.message)}</p>`));
  else if (isPage) await showPage(name).catch((err) => ($("p-body").innerHTML = `<p class="empty bad">${esc(err.message)}</p>`));
  else refresh();
}
window.onhashchange = route;
$("menu").onclick = () => $("side").classList.toggle("open");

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
  const name = location.hash.slice(1);
  if (name in TABLES) showTable(name).catch(() => {});
  api("/approvals?status=pending").then((p) => ($("n-pending").textContent = p.length || "")).catch(() => {});
  loadApprovals().catch(() => {});
  loadStock().catch(() => {});
}

// The header says which model is configured. "Check model" proves it is live with one tiny real call.
api("/health")
  .then((h) => {
    const mock = h.llm_provider === "mock";
    $("health").innerHTML = `<i class="dot ok"></i>Connected · ${mock ? "offline mock, no API key" : `${esc(h.model)} · not checked yet`}`;
    $("ap-model").textContent = mock ? "· offline mock" : `· ${h.model}`;
  })
  .catch(() => ($("health").innerHTML = `<i class="dot breach"></i>API not reachable`));

$("check").onclick = async () => {
  $("check").disabled = true;
  $("health").innerHTML = `<i class="dot"></i>Asking the model…`;
  try {
    const c = await api("/agent/model-check", {});
    $("health").innerHTML = c.live
      ? `<i class="dot ok"></i><b>Live</b> · ${esc(c.model)} answered in ${c.latency_ms} ms (${c.input_tokens + c.output_tokens} tokens)`
      : `<i class="dot breach"></i>Not live · ${esc(c.model)}: ${esc(c.message)}`;
  } catch (err) {
    $("health").innerHTML = `<i class="dot breach"></i>${esc(err.message)}`;
  } finally {
    $("check").disabled = false;
  }
};
route();
