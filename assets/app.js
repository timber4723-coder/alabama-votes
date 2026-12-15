/* Alabama in Congress - front end. No build step, no libraries. */
(function () {
  "use strict";

  const PAGE_SIZE = 40;

  /* ---- Site settings -------------------------------------------------------
     REPO: only needed if you move to a custom domain. On a github.io address
     it's worked out automatically. Example: "yourname/alabama-votes"
     REPORT_EMAIL: optional. Adds an email option to "Report an error". */
  const REPO = "";
  const REPORT_EMAIL = "";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, c =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function pct(v) { return v == null ? "-" : v.toFixed(1) + "%"; }

  function fmtDate(iso) {
    if (!iso) return "";
    const [y, m, d] = iso.split("-").map(Number);
    return new Date(y, m - 1, d).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  }

  function role(m) {
    if (m.chamber === "senate") return "U.S. Senator";
    return m.district ? "U.S. Representative, District " + m.district : "U.S. Representative, At-large";
  }

  function initials(name) {
    return name.split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join("");
  }

  function photo(m, cls) {
    return `<div class="photo ${cls || ""}" data-initials="${esc(initials(m.name))}">
      <img src="${esc(m.photo)}" alt="${esc(m.name)}" loading="lazy"
           onerror="this.parentNode.classList.add('nophoto'); this.remove();"></div>`;
  }

  function partyBadge(m) {
    const cls = m.partyLetter === "R" ? "rep" : m.partyLetter === "D" ? "dem" : "ind";
    return `<span class="badge ${cls}">${esc(m.party)}</span>`;
  }

  /* Plain-English meaning of the official vote question. First match wins. */
  const QUESTION_HELP = [
    [/quorum/i, "Attendance check, not a vote on legislation."],
    [/speaker/i, "Election of the Speaker of the House."],
    [/journal/i, "Routine vote approving the previous day's official record."],
    [/cloture/i, "Vote to end debate so the Senate can move to a vote. Needs 60 votes for most legislation, and a simple majority for nominations."],
    [/nomination|confirmation/i, "Vote to confirm a presidential nominee."],
    [/veto|objections of the president/i, "Vote to override a presidential veto. Needs a two-thirds majority."],
    [/previous question/i, "Procedural vote to end debate on a rule and move to a vote on it."],
    [/recommit/i, "Motion to send the bill back to committee. It's usually the minority party's last chance to change it before final passage."],
    [/suspend the rules/i, "Fast-track vote with limited debate and no amendments. Needs a two-thirds majority, so it's usually used for less controversial bills."],
    [/conference report/i, "Vote on the final compromise version worked out between the House and Senate."],
    [/concur/i, "Vote on whether to accept the other chamber's changes to the bill."],
    [/table/i, "Vote to set a motion aside, which usually kills it."],
    [/motion to proceed/i, "Vote on whether to start debating the measure."],
    [/amendment/i, "Vote on a proposed change to the bill."],
    [/passage|on the bill|on the joint resolution/i, "Final vote to pass the measure in this chamber."],
    [/resolution/i, "Vote to adopt the resolution."],
  ];

  function explain(r) {
    if (/providing for consideration/i.test(r.t || "") && /resolution|previous question/i.test(r.q || "")) {
      return /previous question/i.test(r.q)
        ? "Procedural vote to end debate on a 'rule', the resolution that sets the terms for debating other bills."
        : "Vote on a 'rule', which sets the terms for debating other bills listed in its title.";
    }
    for (const [re, text] of QUESTION_HELP) if (re.test(r.q || "")) return text;
    return "";
  }

  async function getJSON(url) {
    const r = await fetch(url, { cache: "no-cache" });
    if (!r.ok) throw new Error(r.status);
    return r.json();
  }

  function showStatus(html) {
    const el = document.getElementById("status");
    el.innerHTML = html;
    el.hidden = false;
  }

  const NO_DATA = `<strong>Vote data isn't available yet.</strong> It's created the first time the
    update runs, which takes about 1–2 hours. Check the <em>Actions</em> tab on GitHub for progress.`;

  /* ------------------------------------------------------------ index */
  async function renderIndex() {
    let meta;
    try { meta = await getJSON("data/members.json"); }
    catch (e) { showStatus(NO_DATA); return; }

    document.getElementById("updated").textContent =
      "Updated " + new Date(meta.updated).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" }) +
      " · " + meta.houseVotes.toLocaleString() + " House and " + meta.senateVotes.toLocaleString() +
      " Senate roll-call votes since " + meta.since + ".";

    // faces strip at the top
    const facesEl = document.getElementById("faces");
    if (facesEl) {
      facesEl.innerHTML = meta.members.map(m => `<li><a href="member.html?id=${encodeURIComponent(m.id)}">
        <span class="face" data-initials="${esc(initials(m.name))}"><img src="${esc(m.photo)}" alt="" loading="lazy"
          onerror="this.parentNode.classList.add('nophoto'); this.remove();"></span>
        ${esc(m.last)}<span class="seat">${m.chamber === "senate" ? "Senator" : "District " + esc(m.district || "AL")}</span></a></li>`).join("");
    }

    for (const chamber of ["senate", "house"]) {
      const grid = document.getElementById(chamber);
      grid.innerHTML = meta.members.filter(m => m.chamber === chamber).map(m => {
        const s = m.stats || {};
        return `<a class="card" href="member.html?id=${encodeURIComponent(m.id)}">
          ${photo(m)}
          <div class="card-body">
            <div class="name">${esc(m.name)}</div>
            <div class="muted small">${esc(role(m))}</div>
            ${partyBadge(m)}
            <div class="mini-stats">
              <span>Sided with their party <b>${pct(s.partyLinePct)}</b> of the time</span>
              <span>Missed <b>${pct(s.missedPct)}</b> of votes</span>
            </div>
          </div>
        </a>`;
      }).join("") || `<p class="muted">No members found.</p>`;
    }
  }

  /* ------------------------------------------------------------ member */
  function money(n) {
    if (n == null) return "-";
    const a = Math.abs(n);
    if (a >= 1e6) return "$" + (n / 1e6).toFixed(a >= 1e7 ? 1 : 2) + "M";
    if (a >= 1e3) return "$" + Math.round(n / 1e3).toLocaleString() + "K";
    return "$" + Math.round(n).toLocaleString();
  }

  function renderOverview(m, byId) {
    const s = m.stats || {};
    document.getElementById("stats").innerHTML = `
      <div class="stat"><div class="num">${pct(s.partyLinePct)}</div>
        <div class="lbl">Sided with their party</div>
        <div class="sub">on ${(s.withParty || 0).toLocaleString()} of ${(s.partyVotes || 0).toLocaleString()} votes where the parties split</div></div>
      <div class="stat"><div class="num">${pct(s.missedPct)}</div>
        <div class="lbl">Missed votes</div>
        <div class="sub">${(s.missed || 0).toLocaleString()} of ${(s.total || 0).toLocaleString()} votes since ${s.firstVote ? esc(s.firstVote.slice(0, 4)) : "2023"}</div></div>
      <div class="stat"><div class="num">${(m.billCounts && m.billCounts.sponsored || 0).toLocaleString()}</div>
        <div class="lbl">Bills sponsored</div>
        <div class="sub">${(m.billCounts && m.billCounts.law || 0)} became law</div></div>`;

    const c = m.contact || {};
    const lines = [];
    if (c.phone) lines.push(`<a class="btn" href="tel:${esc(c.phone.replace(/[^\d+]/g, ""))}">Call ${esc(c.phone)}</a>`);
    if (c.contactForm) lines.push(`<a class="btn" href="${esc(c.contactForm)}" rel="noopener">Send a message</a>`);
    if (m.website) lines.push(`<a class="btn" href="${esc(m.website)}" rel="noopener">Official website</a>`);
    document.getElementById("contact").innerHTML = (lines.length || c.address) ? `
      <h2>Contact</h2>
      <div class="box">
        <div class="btn-row">${lines.join("")}</div>
        ${c.address ? `<div class="small muted">Washington office: ${esc(c.address)}</div>` : ""}
      </div>` : "";

    const comms = m.committees || [];
    document.getElementById("committees").innerHTML = `
      <h2>Committees</h2>
      ${comms.length ? `<ul class="box list">${comms.map(cm => `<li>
          <b>${esc(cm.name)}</b>${cm.title ? ` <span class="tag">${esc(cm.title)}</span>` : ""}
          ${cm.subs && cm.subs.length ? `<ul class="subs">${cm.subs.map(sc =>
            `<li>${esc(sc.name)}${sc.title ? ` <span class="tag">${esc(sc.title)}</span>` : ""}</li>`).join("")}</ul>` : ""}
        </li>`).join("")}</ul>`
        : `<p class="muted small">No committee assignments listed yet. New members get them early in the session.</p>`}`;

    const ag = (m.agree || []).filter(a => byId[a.id]);
    document.getElementById("agree").innerHTML = ag.length ? `
      <h2>Votes the same way as…</h2>
      <p class="muted small">Share of votes where both cast Yea or Nay and voted the same way.</p>
      <ul class="box list">${ag.map(a => {
        const o = byId[a.id];
        return `<li class="agree-row">
          <a href="member.html?id=${encodeURIComponent(o.id)}">${esc(o.name)}</a>
          <span class="muted small">(${esc(o.partyLetter)}${o.chamber === "house" ? "-" + esc(o.district || "AL") : ""})</span>
          <span class="agree-val"><b>${a.pct.toFixed(1)}%</b> <span class="muted small">of ${a.n.toLocaleString()}</span></span>
        </li>`; }).join("")}</ul>` : "";
  }

  function renderVotes(m, rows) {
    const s = m.stats || {};
    const listEl = document.getElementById("votes");
    if (!rows.length) {
      listEl.innerHTML = `<p class="muted">No recorded votes yet. New members' votes appear after their first roll-call vote.</p>`;
      return;
    }
    const state = { topic: null, filter: "all", q: "", shown: PAGE_SIZE };
    const topics = Object.entries(s.topics || {});
    const topicsEl = document.getElementById("topics");
    document.getElementById("topics-section").hidden = topics.length === 0;
    function drawChips() {
      topicsEl.innerHTML = `<button class="chip ${state.topic ? "" : "on"}" data-t="">All</button>` +
        topics.map(([t, n]) => `<button class="chip ${state.topic === t ? "on" : ""}" data-t="${esc(t)}">${esc(t)} <span>${n}</span></button>`).join("");
    }
    topicsEl.addEventListener("click", e => {
      const b = e.target.closest(".chip");
      if (!b) return;
      state.topic = b.dataset.t || null; state.shown = PAGE_SIZE;
      drawChips(); draw();
    });
    const countEl = document.getElementById("count");
    const moreEl = document.getElementById("more");
    const against = r => r.pu && r.pm && (r.pos === "Yea" || r.pos === "Nay") && r.pos !== r.pm;
    function matches(r) {
      if (state.topic && r.tp !== state.topic) return false;
      if (state.filter === "Yea" && r.pos !== "Yea") return false;
      if (state.filter === "Nay" && r.pos !== "Nay") return false;
      if (state.filter === "missed" && r.pos !== "Not Voting") return false;
      if (state.filter === "against" && !against(r)) return false;
      if (state.q && !((r.b || "") + " " + (r.t || "") + " " + (r.q || "")).toLowerCase().includes(state.q)) return false;
      return true;
    }
    function rowHTML(r) {
      const chamberLbl = r.ch === "house" ? "House" : "Senate";
      const help = explain(r);
      return `<li class="vote">
        <div class="vote-top">
          <span class="pos ${posClass(r.pos)}">${esc(r.pos)}</span>
          <span class="muted small">${esc(fmtDate(r.d))}</span>
        </div>
        <div class="vote-title">${billLabel(r)}${esc(r.t || r.q)}</div>
        <div class="small">${esc(r.q)} · <span class="muted">${esc(r.r)}</span>${r.tot ? ` <span class="muted">(${r.tot[0]}–${r.tot[1]})</span>` : ""}</div>
        ${help ? `<div class="explain small"><b>What this type of vote means:</b> ${esc(help)}</div>` : ""}
        <div class="small muted">
          ${r.pm ? "Party majority: " + esc(r.pm) : "Party split evenly or no majority"}${against(r) ? ' · <span class="flag">Voted against party</span>' : ""}
          · ${esc(r.tp)} · <a href="${esc(r.u)}" rel="noopener">${chamberLbl} roll call ${r.n} (${r.y})</a>
        </div>
      </li>`;
    }
    function draw() {
      const filtered = rows.filter(matches);
      countEl.textContent = filtered.length.toLocaleString() + " vote" + (filtered.length === 1 ? "" : "s");
      listEl.innerHTML = filtered.slice(0, state.shown).map(rowHTML).join("");
      moreEl.hidden = filtered.length <= state.shown;
    }
    let t;
    document.getElementById("search").addEventListener("input", e => {
      clearTimeout(t);
      t = setTimeout(() => { state.q = e.target.value.trim().toLowerCase(); state.shown = PAGE_SIZE; draw(); }, 200);
    });
    document.getElementById("filter").addEventListener("change", e => { state.filter = e.target.value; state.shown = PAGE_SIZE; draw(); });
    moreEl.addEventListener("click", () => { state.shown += PAGE_SIZE; draw(); });
    drawChips(); draw();
  }

  function renderBills(m, bills) {
    const listEl = document.getElementById("bills");
    const sumEl = document.getElementById("bills-summary");
    const moreEl = document.getElementById("bills-more");
    if (!bills.length) {
      sumEl.textContent = "";
      listEl.innerHTML = `<p class="muted">No sponsored bills found since 2023.</p>`;
      document.getElementById("bill-filter").hidden = true;
      return;
    }
    const laws = bills.filter(b => b.law).length;
    sumEl.textContent = `${bills.length} bill${bills.length === 1 ? "" : "s"} and resolutions introduced since 2023 · ${laws} became law. Most bills never get a vote, and that's true for every member.`;
    const state = { law: false, shown: PAGE_SIZE };
    function draw() {
      const rows = bills.filter(b => !state.law || b.law);
      listEl.innerHTML = rows.slice(0, state.shown).map(b => `<li class="vote">
        <div class="vote-top">
          ${b.law ? `<span class="pos yea">Became law</span>` : `<span class="pos other">Introduced</span>`}
          <span class="muted small">${esc(fmtDate(b.d))}</span>
        </div>
        <div class="vote-title">${billLabel(b)}${esc(b.t)}</div>
        ${b.la ? `<div class="small"><span class="muted">Latest action${b.lad ? " (" + esc(fmtDate(b.lad)) + ")" : ""}:</span> ${esc(b.la)}</div>` : ""}
        <div class="small muted">${esc(b.tp)}</div>
      </li>`).join("") || `<p class="muted">None yet.</p>`;
      moreEl.hidden = rows.length <= state.shown;
    }
    document.getElementById("bill-filter").addEventListener("change", e => { state.law = e.target.value === "law"; state.shown = PAGE_SIZE; draw(); });
    moreEl.addEventListener("click", () => { state.shown += PAGE_SIZE; draw(); });
    draw();
  }

  function renderMoney(m, allMembers) {
    const el = document.getElementById("tab-money");
    const latestCycle = Math.max(0, ...(allMembers || []).map(x => (x.money && x.money.cycle) || 0));
    const f = m.money;
    if (!f) {
      el.innerHTML = `<h2>Campaign money</h2><p class="muted">No FEC campaign finance totals available for this member yet.</p>`;
      return;
    }
    const total = f.raised || 0;
    const rows = (f.sources || []).filter(([, v]) => v > 0);
    el.innerHTML = `
      <h2>Campaign money</h2>
      <p class="muted small">From the member's campaign committee filings with the Federal Election Commission,
        ${f.cycle ? `for the ${esc(f.cycle - 1)}–${esc(f.cycle)} two-year reporting period` : ""}${f.to ? `, reported through ${esc(fmtDate(f.to))}` : ""}.
        ${f.cycle && f.cycle < latestCycle ? `This campaign committee has no money reported for the newest period, so its most recent one is shown instead.` : `Every member is shown for the same period so the numbers can be compared.`}</p>
      <div class="stats">
        <div class="stat"><div class="num">${money(f.raised)}</div><div class="lbl">Raised</div></div>
        <div class="stat"><div class="num">${money(f.spent)}</div><div class="lbl">Spent</div></div>
        <div class="stat"><div class="num">${money(f.cash)}</div><div class="lbl">Cash on hand</div></div>
      </div>
      <h2>Where it came from</h2>
      <ul class="box list sources" aria-label="Money raised by source">
        ${rows.map(([label, v]) => {
          const p = total ? (100 * v / total) : 0;
          return `<li>
            <div class="src-top"><span>${esc(label)}</span><span><b>${money(v)}</b> <span class="muted small">${p.toFixed(0)}%</span></span></div>
            <div class="bar" role="presentation"><span style="width:${Math.max(p, 0.5).toFixed(1)}%"></span></div>
          </li>`; }).join("")}
      </ul>
      <p class="muted small">"Other" is calculated by this site as the total raised minus the categories listed above, so it isn't an FEC category.
        "PACs and other committees" includes corporate, union, trade-group and leadership PACs.
        Money spent by outside groups (super PACs) isn't included here because it doesn't go through the campaign.
        <a href="${esc(f.fecUrl)}" rel="noopener">See full filings on FEC.gov</a>.</p>`;
  }

  async function renderMember() {
    const id = new URLSearchParams(location.search).get("id");
    let meta;
    try { meta = await getJSON("data/members.json"); }
    catch (e) { showStatus(NO_DATA); return; }

    const m = meta.members.find(x => x.id === id);
    if (!m) { showStatus("Member not found. <a href='./'>See all members</a>."); return; }
    const byId = Object.fromEntries(meta.members.map(x => [x.id, x]));

    document.title = m.name + " · Alabama in Congress";
    document.getElementById("profile").innerHTML = `
      ${photo(m, "big")}
      <div>
        <h1>${esc(m.name)}</h1>
        <div class="muted">${esc(role(m))}</div>
        ${partyBadge(m)}
        <div class="small muted">Current term began ${esc(fmtDate(m.termStart) || "-")}</div>
      </div>`;

    // tabs (remembered in the URL hash so links and the back button work)
    const tabsEl = document.getElementById("tabs");
    tabsEl.hidden = false;
    const names = ["overview", "votes", "bills", "money"];
    function show(name) {
      if (!names.includes(name)) name = "overview";
      names.forEach(n => {
        document.getElementById("tab-" + n).hidden = n !== name;
        const b = tabsEl.querySelector(`[data-tab="${n}"]`);
        b.classList.toggle("on", n === name);
        b.setAttribute("aria-selected", n === name);
      });
    }
    tabsEl.addEventListener("click", e => {
      const b = e.target.closest("button");
      if (!b) return;
      history.replaceState(null, "", "#" + b.dataset.tab);
      show(b.dataset.tab);
    });
    show(location.hash.slice(1));

    renderOverview(m, byId);
    renderMoney(m, meta.members);
    const [rows, bills] = await Promise.all([
      getJSON("data/members/" + encodeURIComponent(m.id) + ".json").catch(() => []),
      getJSON("data/members/" + encodeURIComponent(m.id) + "-bills.json").catch(() => []),
    ]);
    renderVotes(m, rows);
    renderBills(m, bills);
  }

  /* ------------------------------------------------------------ recent votes */
  function billLabel(r) {
    if (!r.b) return "";
    return r.bl ? `<a href="${esc(r.bl)}" rel="noopener"><b>${esc(r.b)}</b></a> · ` : `<b>${esc(r.b)}</b> · `;
  }

  function posClass(p) {
    return p === "Yea" ? "yea" : p === "Nay" ? "nay" : p === "Not Voting" ? "nv" : "other";
  }

  function recentCard(r, byId) {
    const chamberLbl = r.ch === "house" ? "House" : "Senate";
    const help = explain(r);
    const al = Object.entries(r.al || {})
      .map(([id, pos]) => ({ m: byId[id], pos }))
      .filter(x => x.m)
      .sort((a, b) => (a.m.chamber !== b.m.chamber ? (a.m.chamber === "senate" ? -1 : 1) : (a.m.district || 0) - (b.m.district || 0)));
    const majorities = [r.rm ? "Republican majority: " + esc(r.rm) : "", r.dm ? "Democratic majority: " + esc(r.dm) : ""].filter(Boolean).join(" · ");
    return `<li class="vote">
      <div class="vote-top">
        <span class="chamber ${r.ch}">${chamberLbl}</span>
        <span class="muted small">${esc(fmtDate(r.d))}</span>
      </div>
      <div class="vote-title">${billLabel(r)}${esc(r.t || r.q)}</div>
      <div class="small"><b>${esc(r.q)}</b> · ${esc(r.r)}${r.tot ? ` <span class="muted">(${r.tot[0]}–${r.tot[1]})</span>` : ""}</div>
      ${help ? `<div class="explain small"><b>What this type of vote means:</b> ${esc(help)}</div>` : ""}
      ${majorities ? `<div class="small muted">${majorities}</div>` : ""}
      ${al.length ? `<ul class="al-votes">${al.map(x => `<li>
          <a href="member.html?id=${encodeURIComponent(x.m.id)}">${esc(x.m.last)}</a>
          <span class="muted">(${esc(x.m.partyLetter)}${x.m.chamber === "house" ? "-" + esc(x.m.district || "AL") : ""})</span>
          <span class="pos ${posClass(x.pos)}">${esc(x.pos)}</span></li>`).join("")}</ul>` : ""}
      <div class="small muted">${esc(r.tp)} · <a href="${esc(r.u)}" rel="noopener">Official record: ${chamberLbl} roll call ${r.n} (${r.y})</a></div>
    </li>`;
  }

  async function loadRecent() {
    const [meta, recent] = await Promise.all([getJSON("data/members.json"), getJSON("data/recent.json")]);
    const byId = Object.fromEntries(meta.members.map(m => [m.id, m]));
    return { meta, recent, byId };
  }

  async function renderLatest(limit) {
    const el = document.getElementById("latest");
    if (!el) return;
    try {
      const { recent, byId } = await loadRecent();
      el.innerHTML = recent.slice(0, limit).map(r => recentCard(r, byId)).join("");
      document.getElementById("latest-section").hidden = recent.length === 0;
    } catch (e) { /* no data yet; index already shows a notice */ }
  }

  async function renderRecent() {
    let data;
    try { data = await loadRecent(); }
    catch (e) { showStatus(NO_DATA); return; }
    const { meta, recent, byId } = data;
    document.getElementById("updated").textContent =
      "Updated " + new Date(meta.updated).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" }) +
      " · Showing the latest " + recent.length + " roll-call votes";

    const state = { ch: "all", shown: PAGE_SIZE };
    const listEl = document.getElementById("recent");
    const moreEl = document.getElementById("more");
    function draw() {
      const rows = recent.filter(r => state.ch === "all" || r.ch === state.ch);
      listEl.innerHTML = rows.slice(0, state.shown).map(r => recentCard(r, byId)).join("") ||
        `<p class="muted">No votes found.</p>`;
      moreEl.hidden = rows.length <= state.shown;
    }
    document.getElementById("chamber-filter").addEventListener("click", e => {
      const b = e.target.closest(".chip");
      if (!b) return;
      state.ch = b.dataset.ch; state.shown = PAGE_SIZE;
      document.querySelectorAll("#chamber-filter .chip").forEach(c => c.classList.toggle("on", c === b));
      draw();
    });
    moreEl.addEventListener("click", () => { state.shown += PAGE_SIZE; draw(); });
    draw();
  }

  /* ------------------------------------------------------------ chain of command */
  async function renderChain() {
    const el = document.getElementById("chain-chart");
    if (!el) return;
    let lead, meta;
    try {
      [lead, meta] = await Promise.all([getJSON("data/leadership.json"), getJSON("data/members.json")]);
    } catch (e) {
      el.innerHTML = `<p class="muted small">The leadership chart appears after the first data update runs.</p>`;
      return;
    }
    const alMembers = Object.fromEntries(meta.members.map(m => [m.id, m]));
    const src = lead.sources || {};

    function who(p, chamber) {
      if (!p) {
        const official = chamber === "senate" ? src.senate : src.house;
        return `<div class="who muted">Not listed yet. <a href="${esc(official)}" rel="noopener">See the official list</a></div>`;
      }
      const tag = `${esc(p.party || "")}${p.state ? "-" + esc(p.state) : ""}`;
      const name = p.al && alMembers[p.id]
        ? `<a href="member.html?id=${encodeURIComponent(p.id)}">${esc(p.name)}</a>`
        : esc(p.name);
      return `<div class="who">${name}${tag ? ` <span class="muted">(${tag})</span>` : ""}${p.al ? ' <span class="al-tag">Alabama</span>' : ""}</div>`;
    }

    function node(title, person, chamber, note) {
      return `<div class="node"><div class="role">${esc(title)}</div>${who(person, chamber)}${note ? `<div class="note">${esc(note)}</div>` : ""}</div>`;
    }
    const pair = (a, b) => `<div class="pair">${a}${b}</div>`;
    const link = `<div class="link" aria-hidden="true"></div>`;

    function countsText(c) {
      const names = { R: "Republicans", D: "Democrats", I: "Independents" };
      return Object.entries(c || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${n} ${names[k] || k}`).join(" · ");
    }

    function committeesBlock(chamber) {
      const list = (lead.committees && lead.committees[chamber]) || [];
      if (!list.length) return "";
      const alCount = list.filter(c => (c.chair && c.chair.al) || (c.ranking && c.ranking.al)).length;
      return `<details class="node committees-node">
        <summary><span class="role">Committee chairs &amp; ranking members</span>
          <span class="who">${list.length} committee${list.length === 1 ? "" : "s"}${alCount ? ` · <span class="al-tag">Alabama leads ${alCount}</span>` : ""}</span>
          <span class="note">Tap to see who runs each committee</span></summary>
        <ul class="committee-list">${list.map(c => `<li${(c.chair && c.chair.al) || (c.ranking && c.ranking.al) ? ' class="al-row"' : ""}>
          <b>${esc(c.name)}</b>
          <div class="small">Chair: ${c.chair ? who(c.chair, chamber).replace(/^<div class="who">|<\/div>$/g, "") : '<span class="muted">not listed</span>'}</div>
          <div class="small">Ranking member: ${c.ranking ? who(c.ranking, chamber).replace(/^<div class="who">|<\/div>$/g, "") : '<span class="muted">not listed</span>'}</div>
        </li>`).join("")}</ul>
      </details>`;
    }

    function alabamaBlock(chamber) {
      const ms = meta.members.filter(m => m.chamber === chamber);
      const label = chamber === "senate" ? "Alabama's senators" : "Alabama's representatives";
      return `<div class="node al-node"><div class="role">${label} (${ms.length})</div>
        <ul class="al-members">${ms.map(m => `<li><a href="member.html?id=${encodeURIComponent(m.id)}">${esc(m.name)}</a>
          <span class="muted">(${esc(m.partyLetter)}${chamber === "house" ? "-" + esc(m.district || "AL") : ""})</span></li>`).join("")}</ul>
        <div class="note">Every member answers to the voters who elect them, not to party leaders.</div></div>`;
    }

    const L = lead.leaders || {};
    const S = L.senate || {}, H = L.house || {};
    const senate = `<div class="chamber-col">
      <div class="node chamber-head"><div class="role">U.S. Senate</div><div class="who">100 senators</div><div class="note">${esc(countsText(lead.counts && lead.counts.senate))}</div></div>
      ${link}${node("President of the Senate (Vice President)", S.vicePresident, "senate", "Presides, and votes only to break a tie")}
      ${link}${node("President pro tempore", S.proTempore, "senate", "Presides when the Vice President is away")}
      ${link}${pair(node("Majority Leader", S.majorityLeader, "senate", "Sets the Senate's agenda"), node("Minority Leader", S.minorityLeader, "senate", "Leads the other party"))}
      ${link}${pair(node("Majority Whip", S.majorityWhip, "senate"), node("Minority Whip", S.minorityWhip, "senate"))}
      ${link}${committeesBlock("senate")}
      ${link}${alabamaBlock("senate")}
    </div>`;
    const house = `<div class="chamber-col">
      <div class="node chamber-head"><div class="role">U.S. House</div><div class="who">435 representatives</div><div class="note">${esc(countsText(lead.counts && lead.counts.house))}</div></div>
      ${link}${node("Speaker of the House", H.speaker, "house", "Elected by the whole House. Runs it and sets the agenda.")}
      ${link}${pair(node("Majority Leader", H.majorityLeader, "house", "Schedules bills for votes"), node("Minority Leader", H.minorityLeader, "house", "Leads the other party"))}
      ${link}${pair(node("Majority Whip", H.majorityWhip, "house"), node("Minority Whip", H.minorityWhip, "house"))}
      ${link}${committeesBlock("house")}
      ${link}${alabamaBlock("house")}
    </div>`;

    el.innerHTML = `
      <div class="node root"><div class="role">Congress</div><div class="who">Writes the nation's laws</div><div class="note">535 voting members in two chambers</div></div>
      <div class="split" aria-hidden="true"></div>
      <div class="chambers">${senate}${house}</div>`;

    const asOf = document.getElementById("chain-asof");
    if (asOf && lead.asOf) asOf.textContent = "Names updated automatically · last checked " + fmtDate(lead.asOf) + ".";
  }

  /* ------------------------------------------------------------ votes by issue */
  // Everyday words people search with -> the Library of Congress's official subject term.
  // Words from every side of an issue point to the same term, so results never depend on phrasing.
  const ISSUE_SYNONYMS = {
    "Firearms and explosives": ["gun", "guns", "gun control", "gun rights", "gun violence", "gun safety", "second amendment",
      "2nd amendment", "2a", "firearm", "firearms", "rifle", "rifles", "pistol", "ammunition", "ammo", "concealed carry",
      "background check", "background checks"],
    "Abortion": ["abortion", "abortions", "pro-life", "pro life", "prolife", "pro-choice", "pro choice", "prochoice",
      "reproductive rights", "right to life", "roe", "roe v wade", "unborn"],
  };

  const issueState = { index: null, byId: null, loaded: false, current: null, all: false, shown: 15, sort: "name" };

  function issueMatches(q) {
    const list = issueState.index.subjects;
    q = q.trim().toLowerCase();
    if (q.length < 2) return [];
    const hits = new Map();
    for (const [term, words] of Object.entries(ISSUE_SYNONYMS)) {
      if (words.some(w => w === q || (q.length >= 3 && w.startsWith(q)) || q.includes(w))) {
        const s = list.find(x => x.name === term);
        if (s) hits.set(s.name, { s, rank: 0 });
      }
    }
    for (const s of list) {
      if (!hits.has(s.name) && s.name.toLowerCase().includes(q)) hits.set(s.name, { s, rank: 1 });
    }
    return [...hits.values()].sort((a, b) => a.rank - b.rank || b.s.votes - a.s.votes).map(h => h.s).slice(0, 15);
  }

  function issueChip(s) {
    return `<button class="chip" data-slug="${esc(s.slug)}">${esc(s.name)} <span>${s.bills} bill${s.bills === 1 ? "" : "s"}</span></button>`;
  }

  function drawBrowse() {
    const list = [...issueState.index.subjects].sort(issueState.sort === "votes"
      ? (a, b) => b.votes - a.votes || a.name.localeCompare(b.name)
      : (a, b) => a.name.localeCompare(b.name));
    document.getElementById("issue-all").innerHTML = list.map(s =>
      `<li><button class="linklike" data-slug="${esc(s.slug)}">${esc(s.name)}</button> <span class="muted small">${s.bills} bill${s.bills === 1 ? "" : "s"} · ${s.votes} vote${s.votes === 1 ? "" : "s"}</span></li>`).join("");
  }

  function issueVoteHTML(v) {
    const byId = issueState.byId;
    const chamberLbl = v.ch === "house" ? "House" : "Senate";
    const help = explain({ q: v.q, t: v.vt });
    const al = Object.entries(v.al || {}).map(([id, pos]) => ({ m: byId[id], pos })).filter(x => x.m)
      .sort((a, b) => (a.m.chamber !== b.m.chamber ? (a.m.chamber === "senate" ? -1 : 1) : (a.m.district || 0) - (b.m.district || 0)));
    const maj = [v.rm ? "Republican majority: " + esc(v.rm) : "", v.dm ? "Democratic majority: " + esc(v.dm) : ""].filter(Boolean).join(" · ");
    return `<div class="issue-vote">
      <div class="vote-top"><span class="chamber ${v.ch}">${chamberLbl}${v.fin ? "" : ' · <span class="muted">procedural / amendment</span>'}</span>
        <span class="muted small">${esc(fmtDate(v.d))}</span></div>
      <div class="small"><b>${esc(v.q)}</b> · ${esc(v.r)}${v.tot ? ` <span class="muted">(${v.tot[0]}–${v.tot[1]})</span>` : ""}</div>
      ${help ? `<div class="explain small"><b>What this type of vote means:</b> ${esc(help)}</div>` : ""}
      ${maj ? `<div class="small muted">${maj}</div>` : ""}
      ${al.length ? `<ul class="al-votes">${al.map(x => `<li>
          <a href="member.html?id=${encodeURIComponent(x.m.id)}">${esc(x.m.last)}</a>
          <span class="muted">(${esc(x.m.partyLetter)}${x.m.chamber === "house" ? "-" + esc(x.m.district || "AL") : ""})</span>
          <span class="pos ${posClass(x.pos)}">${esc(x.pos)}</span></li>`).join("")}</ul>`
        : `<div class="small muted">No current Alabama member voted on this.</div>`}
      <div class="small"><a href="${esc(v.u)}" rel="noopener">Official record: ${chamberLbl} roll call ${v.n} (${v.y})</a></div>
    </div>`;
  }

  function drawIssue() {
    const data = issueState.current;
    if (!data) return;
    const broad = issueState.index.broad || 25;
    const rows = data.bills.map(b => ({ b, votes: issueState.all ? b.votes : b.votes.filter(v => v.fin) }));
    const shown = rows.filter(r => r.votes.length);
    // Focused bills first; giant bills that touch many topics go after, under their own heading
    const visible = [...shown.filter(r => r.b.nsub < broad), ...shown.filter(r => r.b.nsub >= broad)];
    const hidden = rows.length - visible.length;
    document.getElementById("issue-title").textContent = data.name;
    document.getElementById("issue-meta").textContent =
      `Official Library of Congress topic · ${data.bills.length} bill${data.bills.length === 1 ? "" : "s"} with recorded votes since 2023`;
    let dividerDone = false;
    document.getElementById("issue-bills").innerHTML = visible.slice(0, issueState.shown).map(({ b, votes }) => {
      const divider = (!dividerDone && b.nsub >= broad)
        ? (dividerDone = true, `<li class="group-head"><h3>Also included in large bills</h3>
            <p class="small muted">These bills cover dozens of topics at once, like yearly spending bills. This topic is only one small part of each.</p></li>`)
        : "";
      return divider + `<li class="vote">
      <div class="vote-title">${b.bl ? `<a href="${esc(b.bl)}" rel="noopener"><b>${esc(b.b)}</b></a>` : `<b>${esc(b.b || "")}</b>`}
        <span class="muted small">(${esc(b.c)}th Congress)</span> · ${esc(b.t)}</div>
      ${b.nsub >= broad ? `<div class="broad small"><b>Covers many topics:</b> the Library of Congress tagged this bill with ${b.nsub} topics, so votes on it may have been mostly about other parts of the bill.</div>` : ""}
      ${b.sum ? `<details class="summary small"><summary>What this bill does (official summary)</summary>
          <p>${esc(b.sum.text)}</p>
          <p class="muted">Congressional Research Service summary${b.sum.version ? ", " + esc(b.sum.version) + " version" : ""}${b.sum.date ? " (" + esc(fmtDate(b.sum.date)) + ")" : ""}. Summaries describe the bill as written at that stage.</p>
        </details>` : `<div class="small muted">No official summary yet. ${b.bl ? `<a href="${esc(b.bl)}" rel="noopener">Read the bill on Congress.gov</a>` : ""}</div>`}
      ${votes.map(issueVoteHTML).join("")}
    </li>`; }).join("") || `<p class="muted">No final votes on this topic. Turn on "Include procedural and amendment votes" to see the rest.</p>`;
    document.getElementById("issue-hidden").textContent = !issueState.all && hidden
      ? `${hidden} more bill${hidden === 1 ? "" : "s"} on this topic had only procedural or amendment votes. Turn on the switch above to see them.` : "";
    document.getElementById("issue-more").hidden = visible.length <= issueState.shown;
  }

  async function openIssue(slug, push) {
    const s = issueState.index.subjects.find(x => x.slug === slug);
    if (!s) return;
    try { issueState.current = await getJSON("data/issues/" + encodeURIComponent(slug) + ".json"); }
    catch (e) { return; }
    issueState.shown = 15;
    document.getElementById("issue-view").hidden = false;
    if (push) history.replaceState(null, "", "#issues/" + slug);
    drawIssue();
    document.getElementById("issue-view").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  async function loadIssues() {
    if (issueState.loaded) return;
    issueState.loaded = true;
    const panel = document.getElementById("tab-issues");
    try {
      const [index, meta] = await Promise.all([getJSON("data/issues-index.json"), getJSON("data/members.json")]);
      issueState.index = index;
      issueState.byId = Object.fromEntries(meta.members.map(m => [m.id, m]));
    } catch (e) {
      panel.insertAdjacentHTML("afterbegin", `<div class="notice">Topics appear after the data update has looked up bill subjects. That takes a night or two after launch.</div>`);
      return;
    }
    const qEl = document.getElementById("issue-q");
    const matchesEl = document.getElementById("issue-matches");
    qEl.addEventListener("input", () => {
      const m = issueMatches(qEl.value);
      matchesEl.innerHTML = m.length ? m.map(issueChip).join("")
        : (qEl.value.trim().length >= 2 ? `<p class="muted small">No matching topic. Try a broader word, or browse all topics.</p>` : "");
    });
    panel.addEventListener("click", e => {
      const b = e.target.closest("[data-slug]");
      if (b) { openIssue(b.dataset.slug, true); return; }
      const so = e.target.closest("[data-sort]");
      if (so) {
        issueState.sort = so.dataset.sort;
        document.querySelectorAll("[data-sort]").forEach(x => x.classList.toggle("on", x === so));
        drawBrowse();
      }
    });
    document.getElementById("issue-all-votes").addEventListener("change", e => { issueState.all = e.target.checked; issueState.shown = 15; drawIssue(); });
    document.getElementById("issue-more").addEventListener("click", () => { issueState.shown += 15; drawIssue(); });
    drawBrowse();
    const m = location.hash.match(/^#issues\/(.+)$/);
    if (m) openIssue(decodeURIComponent(m[1]), false);
  }

  function initVoteTabs() {
    const tabs = document.getElementById("vote-tabs");
    if (!tabs) return;
    function show(name) {
      ["recent", "issues"].forEach(n => {
        document.getElementById("tab-" + n).hidden = n !== name;
        const b = tabs.querySelector(`[data-tab="${n}"]`);
        b.classList.toggle("on", n === name);
        b.setAttribute("aria-selected", n === name);
      });
      if (name === "issues") loadIssues();
    }
    tabs.addEventListener("click", e => {
      const b = e.target.closest("button");
      if (!b) return;
      history.replaceState(null, "", b.dataset.tab === "issues" ? "#issues" : location.pathname);
      show(b.dataset.tab);
    });
    show(location.hash.startsWith("#issues") ? "issues" : "recent");
  }

  /* ------------------------------------------------------------ footer: report an error + source code */
  function repoName() {
    if (REPO) return REPO;
    const m = location.hostname.match(/^([^.]+)\.github\.io$/i);
    if (!m) return null;
    const first = location.pathname.split("/").filter(Boolean)[0];
    return m[1] + "/" + (first && !first.includes(".") ? first : m[1] + ".github.io");
  }

  function initFooter() {
    const el = document.getElementById("footer-links");
    if (!el) return;
    const repo = repoName();
    const links = [];
    if (repo) {
      const q = new URLSearchParams({ template: "report-error.yml", title: "Error: " + document.title, page: location.href });
      links.push(`<a href="https://github.com/${esc(repo)}/issues/new?${q}" rel="noopener">Report an error</a>`);
    }
    if (REPORT_EMAIL) {
      const body = "Page: " + location.href + "\n\nWhat's wrong:\n\nOfficial source showing the correct information (if you have one):\n";
      links.push(`<a href="mailto:${esc(REPORT_EMAIL)}?subject=${encodeURIComponent("Error report: " + document.title)}&body=${encodeURIComponent(body)}">Email a correction</a>`);
    }
    if (repo) {
      links.push(`<a href="https://github.com/${esc(repo)}" rel="noopener">See the code and data</a>`);
      links.push(`<a href="https://github.com/${esc(repo)}/commits/main" rel="noopener">Change history</a>`);
    }
    el.innerHTML = links.join(" · ");
  }
  initFooter();

  window.AlVotes = { renderIndex, renderMember, renderRecent, renderLatest, renderChain, initVoteTabs };
})();
