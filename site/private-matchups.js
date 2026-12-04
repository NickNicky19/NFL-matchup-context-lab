"use strict";

(() => {
  // Only byte-identical owner releases qualify. No file locations or source options are stored.
  const packets = new Map([
    ["14e70ab7cf2f594aeed5b325e1344acb0c112979e99e722523a30f20dfb2980f", {
      description: "Original issued packet",
      contents: "a15cf39d23157705c970607c476d7d755272bf5d96148589b13777f42e71a892",
    }],
    ["cfa34a1232a4289eec8b9bd8a1aeb2940cf8ff61d71ddf99a9b3db5dd5c0af05", {
      description: "Minimized owner packet",
      contents: "f12ac142c47d7d6718ec7834b7d89e9127dc8663f0b36ea146513efa8564880f",
    }],
  ]);
  const permittedSizes = new Set([228175, 225073]);
  const categories = new Map(Object.entries({
    pass_att: "Passing attempts", pass_cmp: "Completions", pass_int: "Interceptions",
    pass_td: "Passing touchdowns", pass_yd: "Passing yards", rush_yd: "Rushing yards",
    rush_att: "Rushing attempts", rec: "Receptions", rec_yd: "Receiving yards",
    rush_rec_yd: "Rushing + receiving yards",
  }));
  const fields = {offense: "team", opponent: "opponent", role: "role", category: "category", book: "book", period: "period"};
  const pageSize = 10;
  const element = id => document.getElementById(id);
  const make = (tag, content) => {
    const node = document.createElement(tag);
    if (content !== undefined) node.textContent = String(content);
    return node;
  };
  const label = (field, value) => {
    if (field === "category") return categories.get(value) ?? value;
    if (field === "book" && value === "sleeper") return "Sleeper";
    if (field === "period" && value === "FULL") return "Full game";
    return value;
  };
  const number = value => Number.isFinite(value) ? value.toLocaleString("en-US", {maximumFractionDigits: 3, useGrouping: false}) : "Unavailable";
  const time = value => {
    if (typeof value === "string" && /(?:Z|\+00:00)$/.test(value)) return value.replace("T", " ").replace(/\+00:00$/, "Z");
    return new Date(value).toISOString().replace("T", " ").replace(/\.000Z$/, "Z");
  };
  const priorShare = (n, known) => known ? `${n} / ${known} (${(100*n/known).toFixed(1)}%)` : "Unavailable";
  let active = null;
  let filtered = [];
  let selected = null;
  let page = 0;
  let generation = 0;

  function reset(message) {
    generation += 1;
    active = null;
    filtered = [];
    selected = null;
    page = 0;
    for (const id of ["details","candidates","matches","scope",...Object.keys(fields)]) element(id).replaceChildren();
    for (const id of ["search","line"]) element(id).value = "";
    element("window").value = "4";
    element("slate").hidden = true;
    element("detail").hidden = true;
    element("clear").disabled = true;
    element("status").textContent = message;
  }

  async function digest(bytes) {
    const sum = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    return Array.from(sum, value => value.toString(16).padStart(2, "0")).join("");
  }

  async function openFile(file) {
    reset("Checking your local file…");
    const request = generation;
    if (!file) {
      reset("Waiting for a local file.");
      return;
    }
    element("clear").disabled = false;
    try {
      if (!permittedSizes.has(file.size)) throw new Error("This file does not match either issued packet.");
      if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) throw new Error("Open this reader in a browser with secure hashing and gzip support.");
      const bytes = await file.arrayBuffer();
      const binding = packets.get(await digest(bytes));
      if (!binding) throw new Error("File SHA-256 differs from the issued and minimized packets.");
      const body = await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer();
      if ((await digest(body)) !== binding.contents) throw new Error("Expanded packet content failed verification.");
      const data = JSON.parse(new TextDecoder().decode(body), (key, value) => key === "options" ? undefined : value);
      if (request !== generation) return;
      active = data;
      for (const [id, field] of Object.entries(fields)) {
        const values = [...new Set(data.cases.map(c => c[field]))].sort((a, b) => String(label(field,a)).localeCompare(label(field,b)));
        const any = make("option", "All"); any.value = "";
        element(id).append(any);
        for (const value of values) {
          const option = make("option", label(field,value)); option.value = value; element(id).append(option);
        }
      }
      element("scope").textContent = `Issued ${time(data.issued_at)} · ${data.cases.length} observed offers · ${new Set(data.cases.map(c => c.game)).size} games. Player identities use Sleeper and GSIS IDs.`;
      element("status").textContent = `${binding.description} verified locally.`;
      element("slate").hidden = false;
      applyFilters();
    } catch (error) {
      if (request !== generation) return;
      reset(error instanceof Error ? error.message : "Could not read this local file.");
      element("packet").value = "";
    }
  }

  function table(columns, data) {
    const wrap = make("div"); wrap.className = "scroll"; wrap.tabIndex = 0; wrap.setAttribute("aria-label", columns.join(", "));
    const grid = make("table"), head = make("thead"), labels = make("tr"), body = make("tbody");
    for (const name of columns) { const th=make("th", name); th.scope="col"; labels.append(th); }
    head.append(labels);
    for (const record of data) {
      const tr = make("tr");
      for (const value of record) tr.append(make("td", value));
      body.append(tr);
    }
    grid.append(head,body); wrap.append(grid); return wrap;
  }

  function describe(entries) {
    const dl = make("dl");
    for (const [name,value] of entries) dl.append(make("dt",name), make("dd",value));
    return dl;
  }

  function showDetail() {
    const target = element("details");
    target.replaceChildren();
    element("detail").hidden = !selected;
    if (!selected) return;
    const c=selected, w=element("window").value, evidence=c.windows[w];
    element("detail-title").textContent = `${label("category",c.category)} · ${c.team} vs ${c.opponent}`;
    target.append(describe([
      ["Player", `Sleeper ${c.player} · GSIS ${c.gsis} · ${c.role}`],
      ["Observed terms", `${label("book",c.book)} · ${label("period",c.period)} · threshold ${number(c.line)}`],
      ["Event", `${c.game} · ESPN ${c.event}`],
      ["Native source updated", time(c.source_updated_ms)], ["Native source observed", time(c.source_observed)],
      ["Decision origin", time(active.issued_at)], ["Game kickoff", time(c.kickoff)],
      ["Evidence cutoff", "Strictly earlier completed weeks through Week 12"],
      ["Overall matchup rank", "Unavailable in the issued packet"],
    ]));
    const heading = w === "all" ? "All earlier weeks" : `Previous ${w} calendar weeks`;
    target.append(make("h3", `${heading} · historical evidence`));
    const observed = [ ["Player",evidence.player,new Set(evidence.player_games).size],
      ["Comparable players against this defense",evidence.defense,evidence.defense_games] ];
    target.append(table(["Population","Known outcomes","NFL games","Over","Under","Mean","Median"],
      observed.map(([name,s,g]) => [name,s.known,g,priorShare(s.over,s.known),priorShare(s.under,s.known),number(s.mean),number(s.median)])));
    target.append(describe([["Prior player appearances",evidence.player_appearances],
      ["Expected offensive snaps",number(evidence.expected_snaps)]]));
    const note=make("p","Historical Over and Under shares count prior player-game outcomes at this threshold. The defensive decision gives each qualifying NFL game equal weight. The expected snap count uses the player’s earlier appearances."); note.className="quiet";target.append(note);

    target.append(make("h3","Original research decisions"));
    const arms=[["Player history",`player-${w}`],["Comparable defense",`defense-${w}`],["Player and defense",`mixed-${w}`],
      ["Unadjusted provider","raw"],["Half Classic","half"],["Full Classic","full"]];
    const rows=arms.map(([name,key])=>{
      const d=c.decisions[key];
      const direction=d?.side === "over" ? "Over" : d?.side === "under" ? "Under" : d ? "Abstain · tie" : "Abstain · unavailable";
      return [name,direction,Number.isFinite(d?.over_score) ? number(d.over_score) : "—",Number.isFinite(d?.point) ? number(d.point) : "—"];
    });
    target.append(table(["Issued method","Direction","Smoothed Over score","Point forecast"],rows));
    const score=make("p","Smoothed scores summarize historical evidence. Calibration and venue settlement are unverified.");score.className="quiet";target.append(score);
    const lists=make("details");lists.append(make("summary","Original ordered selections"));
    const memberships=[];
    for(const [name,arm] of arms){
      for(const cohort of active.lists){
        if(cohort.model!==arm) continue;
        const rank=cohort.ordered.indexOf(c.offer_id);
        if(rank!==-1) memberships.push([name,cohort.side,cohort.capacity,rank+1]);
      }
    }
    lists.append(memberships.length ? table(["Method","Direction list","Capacity","Issued slot"],memberships) : make("p","This offer has no saved slot in the listed methods for this window."));
    target.append(lists);
  }

  function showPage() {
    const first=page*pageSize, shown=filtered.slice(first,first+pageSize), body=element("candidates");
    body.replaceChildren();
    for(const c of shown){
      const tr=make("tr"), td=make("td"), button=make("button",c.player);
      button.type="button";button.setAttribute("aria-label",`View Sleeper ${c.player}, ${label("category",c.category)}, line ${c.line}`);
      if(c===selected) button.setAttribute("aria-current","true");
      button.addEventListener("click",()=>{selected=c; showPage();});
      td.append(button);tr.append(td,make("td",c.role),make("td",`${c.team} vs ${c.opponent}`),make("td",label("category",c.category)),make("td",number(c.line)));
      body.append(tr);
    }
    element("matches").textContent=filtered.length ? `${first+1}–${first+shown.length} of ${filtered.length} offers` : "No offers match these filters.";
    element("prev").disabled=page===0;element("next").disabled=first+pageSize>=filtered.length;
    showDetail();
  }

  function applyFilters(){
    if(!active) return;
    const id=element("search").value.trim().toLowerCase(), threshold=element("line").value.trim();
    filtered=active.cases.filter(c=> (!id || c.player.toLowerCase().includes(id) || c.gsis.toLowerCase().includes(id)) &&
      (!threshold || c.line===Number(threshold)) && Object.entries(fields).every(([key,field])=>!element(key).value || c[field]===element(key).value));
    page=0;selected=filtered[0] ?? null;showPage();
  }

  element("packet").addEventListener("change",()=>openFile(element("packet").files[0]));
  element("clear").addEventListener("click",()=>{element("packet").value="";reset("Packet cleared from the reader.");});
  for(const id of Object.keys(fields))element(id).addEventListener("change",applyFilters);
  for(const id of ["search","line"])element(id).addEventListener("input",applyFilters);
  element("window").addEventListener("change",showDetail);
  for(const [id,step] of [["prev",-1],["next",1]])element(id).addEventListener("click",()=>{page+=step;selected=filtered[page*pageSize] ?? null;showPage();});
  window.addEventListener("pagehide",()=>{element("packet").value="";reset("Waiting for a local file.");});
})();
