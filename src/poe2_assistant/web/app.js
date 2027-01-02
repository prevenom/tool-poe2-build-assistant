"use strict";
/* PoE2 Build Assistant – browser UI. All numbers come from the server (Path of Building). */

const $ = (id) => document.getElementById(id);
const NF = (d = 0) => new Intl.NumberFormat(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const fmt = (v, d = 0) => (v == null || isNaN(v) ? "–" : NF(d).format(v));
const pct = (v, d = 1) => (v == null ? "–" : `${v > 0 ? "+" : v < 0 ? "−" : ""}${fmt(Math.abs(v), d)}\u202f%`);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sign = (v) => (v > 0 ? "pos" : v < 0 ? "neg" : "muted");

// Readable names for PoB's output keys; requirements are better when they go down
const STAT_NAMES = {
  Life: "Life", EnergyShield: "Energy shield", Mana: "Mana", Spirit: "Spirit", SpiritUnreserved: "Unreserved spirit",
  TotalEHP: "Effective HP", Armour: "Armour", Evasion: "Evasion", EvadeChance: "Chance to evade", BlockChance: "Block chance",
  FireResist: "Fire resistance", ColdResist: "Cold resistance", LightningResist: "Lightning resistance", ChaosResist: "Chaos resistance",
  FireResistOverCap: "Fire res over cap", ColdResistOverCap: "Cold res over cap", LightningResistOverCap: "Lightning res over cap",
  Str: "Strength", Dex: "Dexterity", Int: "Intelligence",
  ReqStr: "Strength required", ReqDex: "Dexterity required", ReqInt: "Intelligence required",
  PhysicalMaximumHitTaken: "Largest physical hit", FireMaximumHitTaken: "Largest fire hit", ColdMaximumHitTaken: "Largest cold hit",
  LightningMaximumHitTaken: "Largest lightning hit", ChaosMaximumHitTaken: "Largest chaos hit",
  LifeRegenRecovery: "Life regeneration /s", ManaRegenRecovery: "Mana regeneration /s",
  LifeLeechGainRate: "Life leech /s", ManaLeechGainRate: "Mana leech /s", MovementSpeed: "Movement speed %",
};
const statName = (k) => t(STAT_NAMES[k] || k);
const statTone = (k, diff) => sign(/^Req/.test(k) ? -diff : diff);

async function call(path, body) {
  const opt = body === undefined ? { cache: "no-store" } :
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r, j;
  try { r = await fetch(path, opt); j = await r.json(); }
  catch { throw new Error(t("The assistant server is not reachable. Start it with: poe2-assistant --serve")); }
  if (!r.ok || j.error) throw new Error(j.error || r.statusText);
  return j;
}

/* ---------- State ---------- */
const S = {
  chars: [], char: null, view: null, info: {},
  ov: null, tree: null, ps: null, focus: localStorage.getItem("focus") || "damage", pts: 4,
  sug: null, sel: null, nodeEval: {}, gems: null, gemsBusy: false, cmp: null, cmpBusy: false,
  plan: null, chatBusy: false, busy: new Set(),
};
const VIEWS = ["overview", "tree", "items", "craft", "gems", "plan", "quests", "chat"];
const api = (what) => `/api/c/${encodeURIComponent(S.char)}/${what}`;

function setBusy(key, on) { on ? S.busy.add(key) : S.busy.delete(key); renderStatus(); }

/* ---------- Status bar ---------- */
function renderStatus() {
  const busy = [...S.busy];
  const state = busy.length ? `<span class="dot busy"></span>${esc(t(busy[busy.length - 1]))}…` :
    S.error ? `<span class="dot danger"></span><span class="err">${esc(S.error)}</span>` :
    S.notice ? `<span class="dot ok"></span>${esc(S.notice)}` : `<span class="dot ok"></span>${t("Ready")}`;
  let html = `<div class="grp state">${state}</div>`;
  const o = S.ov;
  if (o && !o.error) {
    const s = o.stats || {};
    const res = ["Fire", "Cold", "Lightning"].map((k) => {
      const miss = s[`Missing${k}Resist`] || 0;
      return `<span class="dot ${miss > 0 ? "warn" : "ok"}" title="${t(k)}"></span><span class="v">${fmt(s[k + "Resist"])}</span>`;
    }).join(" ");
    html = `<div class="grp"><span class="k">${esc(o.main_damage_skill || "DPS")}</span><span class="v big">${fmt(o.main_damage_skill_dps)}</span></div>` +
      `<div class="grp"><span class="k">${t("Life")}</span><span class="v">${fmt(s.Life)}</span></div>` +
      `<div class="grp opt"><span class="k">EHP</span><span class="v">${fmt(s.TotalEHP)}</span></div>` +
      `<div class="grp opt"><span class="k">Res</span>${res}</div>` +
      `<div class="grp push state">${state}</div>`;
  }
  $("status").innerHTML = html;
  renderStatsRail();
}

/* ---------- Stats rail (wide screens): the numbers you look at most ---------- */
function renderStatsRail() {
  const el = $("statsRail"), o = S.ov;
  if (!o || o.error) { el.innerHTML = ""; return; }
  const s = o.stats || {};
  const ln = (label, v, cls = "") => `<div class="ln"><span class="${cls}">${label}</span><span class="v">${v}</span></div>`;
  const attr = (k, cls) => {
    const short = (s["Req" + k] || 0) > (s[k] || 0);
    return ln(t(STAT_NAMES[k]), `<span class="${short ? "neg" : ""}">${fmt(s[k])}</span> <small>/ ${fmt(s["Req" + k])}</small>`, cls);
  };
  const res = (k, cls) => {
    const v = s[k + "Resist"], max = (v || 0) + (s[`Missing${k}Resist`] || 0);
    return ln(t(k), `<span class="${v < max && (k !== "Chaos" || o.weak_spots?.chaos_resistance_endgame) ? "neg" : ""}">${fmt(v)}</span> <small>/ ${fmt(max)}</small>`, cls);
  };
  el.innerHTML = `<div class="lbl">${esc(o.main_damage_skill || "DPS")}</div><div class="big">${fmt(o.main_damage_skill_dps)}</div>` +
    `<div class="pair">` + [["Life", s.Life], ["Mana", s.Mana], ["Spirit free", s.SpiritUnreserved], ["EHP", s.TotalEHP]]
      .map(([k, v]) => `<div><div class="lbl">${t(k)}</div><div class="v">${fmt(v)}</div></div>`).join("") + `</div>` +
    `<h4>${t("Attributes")}</h4>` + attr("Str", "c-str") + attr("Dex", "c-dex") + attr("Int", "c-int") +
    `<h4>${t("Resistances")}</h4>` + res("Fire", "c-fire") + res("Cold", "c-cold") + res("Lightning", "c-light") + res("Chaos", "c-chaos") +
    `<h4>${t("Largest hit you survive")}</h4>` +
      ln(t("Physical"), fmt(s.PhysicalMaximumHitTaken)) + ln(t("Fire"), fmt(s.FireMaximumHitTaken), "c-fire") +
      ln(t("Cold"), fmt(s.ColdMaximumHitTaken), "c-cold") + ln(t("Lightning"), fmt(s.LightningMaximumHitTaken), "c-light") +
      ln(t("Chaos"), fmt(s.ChaosMaximumHitTaken), "c-chaos") +
    `<h4>${t("Other")}</h4>` + ln(t("Evasion"), fmt(s.Evasion)) + ln(t("Armour"), fmt(s.Armour)) +
      ln(t("Move speed"), pct(s.MovementSpeed)) + ln(t("Life leech /s"), fmt(s.LifeLeechGainRate));
}

/* ---------- Views ---------- */
function show(v) {
  if (!VIEWS.includes(v)) v = "overview";
  if (v === "chat" && matchMedia("(min-width: 1180px)").matches) v = S.view && S.view !== "chat" ? S.view : "overview";
  S.view = v; localStorage.setItem("view", v);
  document.body.dataset.v = v;
  // Inactive views are hidden for screen readers and page text too, not only visually
  document.querySelectorAll(".view").forEach((m) => (m.hidden = m.id !== `view-${v}`));
  document.querySelectorAll(".nav button").forEach((b) => {
    b.classList.toggle("on", b.dataset.v === v);
    b.setAttribute("aria-current", b.dataset.v === v ? "page" : "false");
  });
  if (v === "tree") { loadTree(); queueDraw(); }
  if (v === "plan") loadPlan();
  if (v === "quests") loadQuests();
  if (v === "craft") loadCraft();
  if (v === "items") loadSlots();
  if (v === "chat") scrollChat();
  renderView();
}
function renderView() {
  if (!S.char) return;
  ({ overview: renderOverview, tree: renderInspector, items: renderItems, gems: renderGems, plan: renderPlan, quests: renderQuests, craft: renderCraft }[S.view] || (() => {}))();
}
document.querySelectorAll(".nav button").forEach((b) => (b.onclick = () => show(b.dataset.v)));
matchMedia("(min-width: 1180px)").addEventListener("change", () => { if (S.view === "chat") show("overview"); });

/* ---------- Overview ---------- */
function bar(name, v, max, tone, cap, txt) {
  return `<div class="bar"><span>${esc(name)}</span><span class="track"><span class="fill ${tone}" style="width:${Math.max(0, Math.min(100, (v / max) * 100))}%"></span>` +
    (cap ? `<span class="cap" style="left:${(cap / max) * 100}%"></span>` : "") + `</span><span class="v">${txt}</span></div>`;
}
function renderOverview() {
  const el = $("view-overview"), o = S.ov;
  if (!o) { el.innerHTML = `<div class="msg">${t("Loading the build…")}</div>`; return; }
  if (o.error) { el.innerHTML = `<div class="msg err">${esc(o.error)}</div>`; return; }
  const s = o.stats || {}, w = o.weak_spots || {};
  const skills = Object.entries(o.dps || {}).sort((a, b) => b[1].dps - a[1].dps).filter(([n]) => n !== o.main_damage_skill);
  const resRow = (k) => {
    const v = s[k + "Resist"], miss = s[`Missing${k}Resist`] || 0, max = v + miss;
    // Chaos counts like the elemental resistances once it is an endgame target
    return bar(t(k), Math.max(0, v), 90, k === "Chaos" && !w.chaos_resistance_endgame ? (v > 0 ? "ok" : "") : miss > 0 ? (miss > 5 ? "danger" : "warn") : "ok", max, `${fmt(v)}<small>/ ${fmt(max)}</small>`);
  };
  // Attributes as bars against their requirement (the marker), so a shortfall is visible at a glance
  const attrRow = (a, cls) => {
    const v = s[a] || 0, req = s["Req" + a] || 0, max = Math.max(v, req, 1) * 1.15;
    return `<div class="bar attr"><span class="${cls}">${t(STAT_NAMES[a])}</span><span class="track"><span class="fill ${v < req ? "danger" : "ok"}" style="width:${(v / max) * 100}%"></span>` +
      `<span class="cap" style="left:${(req / max) * 100}%"></span></span><span class="v">${fmt(v)}<small>/ ${fmt(req)}</small></span></div>`;
  };
  // Facts built from the numbers, so they can be shown in the interface language
  const facts = [];
  ["Fire", "Cold", "Lightning"].forEach((k) => {
    const miss = s[`Missing${k}Resist`] || 0;
    if (miss > 0) facts.push([miss > 5 ? "danger" : "warn", t("{res} resistance {v} %, {n} below max", { res: t(k), v: fmt(s[k + "Resist"]), n: fmt(miss) })]);
  });
  Object.entries(w.missing_attributes || {}).forEach(([a, n]) => facts.push(["danger", t("{attr} is {n} short: some items or gems are inactive", { attr: t(STAT_NAMES[a]), n: fmt(n) })]));
  (w.empty_slots || []).forEach((x) => facts.push(["danger", t("Empty slot: {slot}", { slot: t(x) })]));
  if (o.amuletWithoutAnoint) facts.push(["warn", t("The amulet has no anoint. The Tree view rates every notable for it.")]);
  const fs = (o.freeJewelSockets || [])[0];
  if (fs != null) facts.push(["warn", fs ? t(fs === 1 ? "A free jewel socket is {n} point away (see Tree)." : "A free jewel socket is {n} points away (see Tree).", { n: fs }) : t("An allocated jewel socket is empty (see Tree).")]);
  (o.equipment || []).filter((e) => /^(Weapon|Helmet|Body|Gloves|Boots)/.test(e.slot) && e.item.baseLevel != null && o.level - e.item.baseLevel >= 20)
    .sort((a, b) => a.item.baseLevel - b.item.baseLevel).slice(0, 3)
    .forEach((e) => facts.push(["", t("Old base: {slot} – {item}, base level {lvl}", { slot: t(e.slot), item: e.item.name, lvl: e.item.baseLevel })]));
  const ce = w.chaos_resistance_endgame;  // endgame: chaos resistance is a target like the elemental ones
  if (ce) facts.push([ce.chaos_max_hit_is_the_lowest_of_all_types ? "danger" : "warn",
    t("Chaos resistance {v} % of {max} %, {n} below max (endgame target)", { v: fmt(ce.current), max: fmt(ce.max), n: fmt(ce.missing) }) +
    (ce.chaos_max_hit_is_the_lowest_of_all_types ? " " + t("Your smallest max hit is chaos.") : "")]);
  else facts.push(["", t("Chaos resistance {v} % of {max} %", { v: fmt(s.ChaosResist), max: fmt((s.ChaosResist || 0) + (s.MissingChaosResist || 0)) })]);
  const eq = (o.equipment || []).filter((e) => !/^(Flask|Charm)/.test(e.slot));
  const hasBase = (slot) => /^(Weapon|Helmet|Body|Gloves|Boots)/.test(slot);
  el.innerHTML = `<div class="page-head"><h1>${t("Overview")}</h1><span class="sub">${esc(t(o.class))}${o.ascendancy ? " · " + esc(o.ascendancy) : ""} · ${t("level {n}", { n: o.level })}</span></div>` +
    // Fixed layout: rows whose panels share one height (see .ov in app.css)
    `<div class="ov">` +
    `<section class="panel hero ov-hero"><div class="hero-main"><div class="skill">${esc(o.main_damage_skill || t("No damage skill"))}</div>` +
      `<div class="value">${fmt(o.main_damage_skill_dps)}<small>DPS</small></div>` +
      (o.skill_selected_in_pob_deals_no_damage ? `<div class="note">${esc(t("The skill selected in PoB ({skill}) deals no damage, so the strongest damage skill is shown.", { skill: o.skill_selected_in_pob_deals_no_damage }))}</div>` : "") +
      ((o.config || []).some((c) => c.setByAssistant) ? `<div class="note">${esc(t("Counted as critting regularly, so bonuses for 'no Critical Hit recently' are left out. PoB's own window shows more."))}</div>` : "") +
      ((o.mechanicsNotCalculated || []).some((m) => !m.settingOn) ? `<div class="note">${esc(t("Not in this number (PoB does not calculate it): {list}", { list: o.mechanicsNotCalculated.filter((m) => !m.settingOn).map((m) => t(m.mechanic)).join(", ") }))}</div>` : "") +
      ((o.mechanicsNotCalculated || []).some((m) => m.settingOn && m.pobSetting === "Are you in Stealth?") ? `<div class="note">${esc(t("“Are you in Stealth?” is on in PoB: it gives the Ambush and Stealth bonuses to every hit, so this number is too high for steady attacks."))}</div>` : "") +
      `</div><div class="rows hero-skills">${skills.map(([n, d]) =>
        `<div class="row"><span class="n">${esc(n)}</span><span class="v">${fmt(d.dps)}</span></div>`).join("")}</div></section>` +
    `<section class="panel ov-def"><h2>${t("Defence")}</h2><div class="kvs three">` +
      [["Life", s.Life], ["Energy shield", s.EnergyShield], ["Mana", s.Mana], ["EHP", s.TotalEHP], ["Evasion", s.Evasion], ["Armour", s.Armour],
       ["Spirit free", s.SpiritUnreserved], ["Move speed", s.MovementSpeed, "%"], ["Life leech /s", s.LifeLeechGainRate]]
        .map(([k, v, u]) => `<div class="kv"><div class="k">${t(k)}</div><div class="v">${u ? pct(v) : fmt(v)}</div></div>`).join("") +
    `</div></section>` +
    `<section class="panel ov-res"><h2>${t("Resistances")}</h2>${["Fire", "Cold", "Lightning", "Chaos"].map(resRow).join("")}</section>` +
    `<section class="panel ov-attr"><h2>${t("Attributes")}<span class="sub">${t("value / required")}</span></h2>` +
      attrRow("Str", "c-str") + attrRow("Dex", "c-dex") + attrRow("Int", "c-int") + `</section>` +
    `<section class="panel ov-facts"><h2>${t("Worth a look")}</h2><div class="facts">${facts.map(([tone, x]) =>
      `<div class="fact"><span class="dot ${tone}"></span><span>${esc(x)}</span></div>`).join("")}</div></section>` +
    renderHistory() +
    `<section class="panel ov-eq"><h2>${t("Equipment")}</h2><div class="eq-grid">` +
      eq.map((e) => `<div class="eq"><div class="slot">${esc(t(e.slot))}</div><div class="name">${esc(e.item.name)}</div>` +
        `<div class="base">${hasBase(e.slot) && e.item.baseLevel != null ? esc(t("base level {n}", { n: e.item.baseLevel })) : "&nbsp;"}</div></div>`).join("") +
    `</div></section>` +
    `</div>`;
}

/* ---------- History of imports (snapshots when the build file changed) ---------- */
async function loadHistory() {
  try { S.hist = (await call(api("history"))).entries; } catch { S.hist = []; }
  if (S.view === "overview") renderOverview();
}
function historyChip(c) {
  const sg = (d) => (d > 0 ? "pos" : d < 0 ? "neg" : "");
  if (c.kind === "level") return [`${t("Level")} ${c.from} → ${c.to}`, "pos"];
  if (c.kind === "points") return [t("{n} passive points", { n: (c.diff > 0 ? "+" : "") + c.diff }), sg(c.diff)];
  if (c.kind === "item") return [`${t(c.slot)}: ${c.to || t("(empty)")}`, ""];
  if (c.kind === "gem") return [c.from == null ? t("{gem} new", { gem: c.name }) : c.to == null ? t("{gem} removed", { gem: c.name })
    : `${c.name} ${c.from} → ${c.to}`, c.to == null ? "neg" : "pos"];
  if (c.kind === "gemQuality") return [t("{gem} quality {a} → {b} %", { gem: c.name, a: c.from, b: c.to }), sg(c.to - c.from)];
  if (c.kind === "itemQuality") return [t("{slot} quality {a} → {b} %", { slot: t(c.slot), a: c.from, b: c.to }), sg(c.to - c.from)];
  if (c.kind === "weaponDps") return [t("{slot} physical DPS {a} → {b}", { slot: t(c.slot), a: fmt(c.from, 1), b: fmt(c.to, 1) }), sg(c.to - c.from)];
  if (c.kind === "stat") {
    const d = (c.to ?? 0) - (c.from ?? 0);
    const name = c.key === "dps" ? `${c.skill || "DPS"} DPS` : statName(c.key);
    const up = /^Req/.test(c.key) ? -d : d;
    return [`${name} ${fmt(c.from)} → ${fmt(c.to)}`, sg(up)];
  }
  return [JSON.stringify(c), ""];
}
function renderHistory() {
  const h = S.hist;
  if (!h || !h.length) return `<section class="panel ov-hist"><h2>${t("History")}</h2><div class="empty">${t("Appears after the next import.")}</div></section>`;
  const when = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  return `<section class="panel ov-hist"><h2>${t("History")}<span class="sub">${t("{n} entries", { n: h.length })}</span></h2>` +
    h.slice(0, 8).map((e) => `<div class="hist"><div class="when">${esc(when(e.at))}</div><div class="chips">` +
      (e.changes.length ? e.changes.slice(0, 12).map((c) => { const [txt, cls] = historyChip(c); return `<span class="chip ${cls}">${esc(txt)}</span>`; }).join("")
        : `<span class="chip">${t("First snapshot")}</span>`) + `</div></div>`).join("") + `</section>`;
}

/* ---------- Items ---------- */
const SLOTS = ["auto", "Weapon 1", "Weapon 2", "Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt"];
function renderItems() {
  const el = $("view-items");
  if (!el.dataset.ready) {
    el.innerHTML = `<div class="page-head"><h1>${t("Compare an item")}</h1><span class="sub">${t("Hover the item in game, press Ctrl+C, paste it here.")}</span></div>` +
      `<div class="item-cols"><section class="panel item-form"><div class="form">` +
      `<textarea id="itemText" placeholder="Item Class: Daggers&#10;Rarity: Rare&#10;…"></textarea>` +
      `<div class="line"><label>${t("Slot")} <select id="itemSlot">${SLOTS.map((s) => `<option value="${s}">${s === "auto" ? t("Automatic") : t(s)}</option>`).join("")}</select></label>` +
      `<button class="btn primary" id="itemGo" style="align-self:end">${t("Compare")}</button>` +
      `<button class="btn" id="priceGo" style="align-self:end" hidden>${t("Price check")}</button></div></div></section>` +
      `<section class="panel price-panel" id="itemPrice" hidden></section><div id="itemResult"></div></div><div id="slotNeeds"></div>`;
    el.dataset.ready = "1";
    setupPrice();
    $("itemGo").onclick = compareItem;
  }
  renderSlotNeeds();
  const r = $("itemResult");
  if (S.cmpBusy) { r.innerHTML = `<div class="busy-line"><span class="dot busy"></span>${t("Calculating in Path of Building…")}</div>`; return; }
  if (!S.cmp) { r.innerHTML = ""; return; }
  if (S.cmp.error) { r.innerHTML = `<div class="panel err" style="margin-top:14px">${esc(S.cmp.error)}</div>`; return; }
  const c = S.cmp;
  if (c.kind === "jewel") { renderJewel(r, c); return; }
  r.innerHTML = `<div class="page-head" style="margin-top:22px"><h1>${esc(c.item?.name)}</h1><span class="sub">${esc(t("compared on {skill}", { skill: c.main_skill }))}</span></div>` +
    (c.lines_not_calculated?.length ? `<div class="warnbox">${esc(t("PoB does not understand these lines, they are missing from the numbers: {lines}", { lines: c.lines_not_calculated.join("; ") }))}</div>` : "") +
    `<div class="grid same-height">` + c.options.map((o, i) => o.error ? `<section class="panel err">${esc(t(o.slot))}: ${esc(o.error)}</section>` :
      `<section class="panel"><h2>${i === 0 && c.options.length > 1 ? t("Best: ") : ""}${esc(t(o.slot))}<span class="sub">${esc(t("replaces {item}", { item: o.replaces?.name || t(o.replaces) }))}</span></h2>` +
      `<div class="hero"><div class="value ${sign(o.main_skill_damage_percent)}" style="font-size:40px">${pct(o.main_skill_damage_percent)}<small>${esc(c.main_skill)} DPS</small></div></div>` +
      `<div class="facts">` +
        `<div class="fact"><span class="dot ${o.all_attribute_requirements_met ? "ok" : "danger"}"></span>${o.all_attribute_requirements_met ? t("Attribute requirements met") :
          t("Missing attributes: {list}", { list: Object.entries(o.missing_attributes).map(([a, n]) => `${t(STAT_NAMES[a])} ${fmt(n)}`).join(", ") })}</div>` +
        (o.attribute_swap ? `<div class="fact"><span class="dot ${o.attribute_swap.enough ? "ok" : "danger"}"></span>${esc(swapText(o.attribute_swap))}</div>` : "") +
        (o.mana_balance ? `<div class="fact"><span class="dot ${o.mana_balance.per_second < 0 ? "warn" : "ok"}"></span>${esc(manaText(o.mana_balance.per_second, o.mana_balance.empty_after_seconds) +
          (o.mana_balance.before ? ` (${t("now")}: ${manaValue(o.mana_balance.before.per_second, o.mana_balance.before.empty_after_seconds)})` : ""))}</div>` : "") +
        `<div class="fact"><span class="dot ${o.resistances_below_max_after.length ? "warn" : "ok"}"></span>${o.resistances_below_max_after.length ?
          esc(t("Below max afterwards: {list}", { list: Object.entries(o.resistances_missing_after || {})
            .map(([k, n]) => t("{res} {v} % ({n} missing)", { res: t(k), v: fmt(o.resistances[k]?.after), n: fmt(n) })).join(", ") })) : t("All resistances at max")}</div>` +
        (o.skills_lost?.length ? `<div class="fact"><span class="dot danger"></span>${esc(t("Skills lost with the swap: {list}", { list: o.skills_lost.join(", ") }))}</div>` : "") +
        (o.skills_gained?.length ? `<div class="fact"><span class="dot ok"></span>${esc(t("New skills from this item: {list}", { list: o.skills_gained.join(", ") }))}</div>` : "") +
        (o.at_max_quality_values ? `<div class="fact"><span class="dot warn"></span>${esc(t("At {q} % quality: {skill} damage {pct} (the numbers here use the item's real quality)", { q: o.at_max_quality_values.quality, skill: c.main_skill, pct: pct(o.at_max_quality_values.main_skill_damage_percent) }))}</div>` : "") + `</div>` +
      `<table class="t" style="margin-top:10px"><tr><th>${t("Resistance")}</th><th class="v">${t("Before")}</th><th class="v">${t("After")}</th></tr>` +
        Object.entries(o.resistances).map(([k, v]) => `<tr><td>${t(k)}</td><td class="v">${fmt(v.before)}</td><td class="v ${v.after !== v.before ? sign(v.after - v.before) : ""}">${fmt(v.after)}</td></tr>`).join("") + `</table>` +
      (Object.keys(o.other_stats_changed).length ? `<table class="t" style="margin-top:10px"><tr><th>${t("Other changes")}</th><th class="v">${t("Before → after")}</th><th class="v">${t("Change")}</th></tr>` +
        Object.entries(o.other_stats_changed).map(([k, v]) => `<tr><td>${esc(statName(k))}</td><td class="v">${fmt(v.before, v.before % 1 ? 1 : 0)} → ${fmt(v.after, v.after % 1 ? 1 : 0)}</td>` +
          `<td class="v ${statTone(k, v.diff)}">${v.diff > 0 ? "+" : ""}${fmt(v.diff, Math.abs(v.diff) < 10 ? 1 : 0)}</td></tr>`).join("") + `</table>` : "") +
      `<details class="note"><summary>${t("Damage of all skills")}</summary><table class="t">` +
        Object.entries(o.damage).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="v">${fmt(v.before)} → ${fmt(v.after)}</td><td class="v ${sign(v.percent)}">${pct(v.percent)}</td></tr>`).join("") +
      `</table></details></section>`).join("") + `</div>` + appraisalHtml(c.appraisal, c.options[0]);
}
// Use, craft or sell? Facts from PoB; prices only on the trade site (the tool does not search there)
function appraisalHtml(a, best) {
  if (!a) return "";
  if (a.error) return `<div class="note">${esc(t("No assessment: {e}", { e: a.error }))}</div>`;
  const v = a.verdict || {};
  const tierText = (m) => m.tier ? `T${m.tier}/${m.tiers}` + (m.best_tier_at_item_level && m.best_tier_at_item_level !== m.tier ? ` · ${t("best possible T{n}", { n: m.best_tier_at_item_level })}` : "") : "–";
  const use = `<section class="panel"><h2>${t("For you")}</h2><div class="hero"><div class="value ${v.use ? "pos" : "muted"}" style="font-size:24px">${v.use ? t("Use it") : t("No gain for you")}</div></div>` +
    `<div class="note">${esc(t("{skill} {dps}, EHP {ehp} in {slot}", { skill: S.cmp.main_skill, dps: pct(best?.main_skill_damage_percent), ehp: pct(best?.ehp_percent), slot: t(best?.slot || "") }))}</div></section>`;
  let craft;
  if (!a.craftable) {
    craft = `<div class="note">${t(a.corrupted ? "Corrupted: it cannot be crafted on." : a.sanctified ? "Sanctified: it cannot be crafted on." : "Only rare and magic items can be crafted on.")}</div>`;
  } else {
    const open = (a.open_prefixes || 0) + (a.open_suffixes || 0);
    craft = `<div class="fact"><span class="dot ${open ? "ok" : "warn"}"></span>${esc(t("Free: {p} prefix, {s} suffix", { p: a.open_prefixes, s: a.open_suffixes }))}</div>` +
      (a.best_crafts?.length ? `<table class="t" style="margin-top:8px"><tr><th>${t("Best addition")}</th><th class="v">DPS</th><th class="v">EHP</th></tr>` +
        a.best_crafts.slice(0, 4).map((o) => `<tr><td>${esc(o.modifier)}<div class="sub">${t(o.type)} · T${o.tier}${o.essences ? " · " + esc(t("Essence: {list}", { list: o.essences.slice(-1)[0] })) : ""}</div></td>` +
          `<td class="v ${sign(o.main_skill_damage_percent)}">${pct(o.main_skill_damage_percent)}</td><td class="v ${sign(o.ehp_percent)}">${pct(o.ehp_percent)}</td></tr>`).join("") + `</table>` +
        `<div class="note">${t("With a middle roll. Omens can aim an Exalted Orb at the free side (see Crafting).")}</div>` : "") +
      (a.weakest_modifier ? `<div class="fact"><span class="dot warn"></span>${esc(t(a.weakest_modifier.type === "Prefix" ? "Weakest: {m} ({tier}, best possible T{best}). Omen of {side} Annulment removes one of the prefixes, an Exalted Orb then adds a new one." : "Weakest: {m} ({tier}, best possible T{best}). Omen of {side} Annulment removes one of the suffixes, an Exalted Orb then adds a new one.", {
        m: a.weakest_modifier.text, tier: "T" + a.weakest_modifier.tier, best: a.weakest_modifier.best_tier_at_item_level,
        side: a.weakest_modifier.type === "Prefix" ? "Sinistral" : "Dextral" }))}</div>` : "");
  }
  const crafting = `<section class="panel"><h2>${t("Crafting")}<span class="sub">${v.craft ? t("worth a try") : t("little to gain")}</span></h2>${craft}</section>`;
  const sell = `<section class="panel"><h2>${t("Selling")}<span class="sub">${t("{n} top-tier modifiers", { n: a.top_tier_modifiers })}</span></h2>` +
    `<div class="fact"><span class="dot ${v.sell_check ? "ok" : "muted"}"></span>${v.sell_check ? t("Several top tiers and no use for you: check the price.") : v.use ? t("Better used than sold.") : t("Few top tiers: probably worth little (estimate).")}</div>` +
    `<div class="line" style="margin-top:8px"><a class="btn small" href="https://www.pathofexile.com/trade2" target="_blank" rel="noopener noreferrer">${t("Open the trade site")}</a></div>` +
    `<div class="note">${t("The tool knows no prices. Search for the base with these modifiers yourself.")}</div></section>`;
  const mods = `<section class="panel span2"><h2>${t("Modifiers")}<span class="sub">${esc(t("Item level {n} · {p}/{l} prefixes · {s}/{l} suffixes", { n: a.item_level, p: a.prefixes, s: a.suffixes, l: a.limit }))}</span></h2>` +
    `<table class="t"><tr><th>${t("Modifier")}</th><th>${t("Type")}</th><th class="v">${t("Tier")}</th></tr>` +
    a.modifiers.map((m) => `<tr><td>${esc(m.text)}</td><td>${t(m.type)}${m.source !== "natural" ? " · " + t(m.source) : ""}</td><td class="v">${tierText(m)}</td></tr>`).join("") +
    a.implicit_lines.map((l) => `<tr><td>${esc(l)}</td><td>${t("Implicit")}</td><td class="v">–</td></tr>`).join("") +
    a.unknown_lines.map((l) => `<tr><td>${esc(l)}</td><td class="muted">${t("not recognised")}</td><td class="v">–</td></tr>`).join("") + `</table></section>`;
  return `<div class="page-head" style="margin-top:22px"><h1>${t("Use, craft or sell?")}</h1></div><div class="grid">${use}${crafting}${sell}${mods}</div>`;
}
// A jewel is tried in the jewel sockets of the passive tree (allocated ones and those within reach)
// Price check by Exiled Exchange 2, a separate program the player installed: its price window next to the comparison.
// It asks the trade site itself, once per click here.
async function setupPrice() {
  if (!["127.0.0.1", "localhost"].includes(location.hostname)) return;
  try { if (!(await call("/api/ee2")).installed) return; } catch { return; }
  const go = $("priceGo"); if (!go) return;
  go.hidden = false; go.onclick = priceCheck;
}
async function priceCheck() {
  const text = $("itemText").value.trim(), el = $("itemPrice"), go = $("priceGo");
  if (!text) { $("itemText").focus(); return; }
  const head = (sub) => `<h2>${t("Price")}<span class="sub">${esc(sub)}</span></h2>`;
  el.hidden = false; go.disabled = true;
  const mods = S.char ? call(api("pricemods"), { text }).catch(() => null) : null;   // the check works without it, too
  try {
    let i = await call("/api/ee2");
    if (!i.running) {
      el.innerHTML = head("Exiled Exchange 2") + `<div class="busy-line"><span class="dot busy"></span>${t("Starting Exiled Exchange 2 (up to half a minute)…")}</div>`;
      i = await call("/api/ee2/start", {});
    }
    let f = el.querySelector("iframe");
    if (!f || f.dataset.settings !== i.settings) {       // first time, or its settings (league) changed
      el.innerHTML = head(t("Exiled Exchange 2 · league {l}", { l: i.league || "?" })) + `<div class="price-hints"></div><iframe class="ee2" title="Exiled Exchange 2" allow="clipboard-write"></iframe>` +
        `<div class="note">${t("It asks the trade site itself; GGG tolerates such tools but does not approve them. League and filters: Shift + Space in the game.")}</div>`;
      f = el.querySelector("iframe");
      f.dataset.settings = i.settings;
      await new Promise((ok, bad) => {
        const done = (e) => { if (e.source === f.contentWindow && e.data?.ee2Ready) { removeEventListener("message", done); ok(); } };
        addEventListener("message", done);
        setTimeout(() => bad(new Error(t("Exiled Exchange 2 did not load. Try again."))), 20000);
        f.src = i.url + "/";
      });
    }
    priceHints(el.querySelector(".price-hints"), mods);
    const late = new Promise((ok) => setTimeout(ok, 15000));
    f.contentWindow.postMessage({ ee2Item: text, ee2Mods: (await Promise.race([mods, late]))?.tiers || [] }, i.url);
  } catch (e) { el.innerHTML = head("Exiled Exchange 2") + `<div class="err">${esc(e.message)}</div>`; }
  go.disabled = false;
}
// Above the price window: a warning if it searches another league, and the modifiers that make the price
async function priceHints(el, found) {
  const mine = el.dataset.run = String(Date.now());
  el.innerHTML = "";
  if (!S.char) return;
  const put = (cls, html) => { if (el.dataset.run === mine) el.insertAdjacentHTML(cls === "warnbox" ? "afterbegin" : "beforeend", `<div class="${cls}">${html}</div>`); };
  const league = call(api("league")).then((r) => {
    if (r.wrong) put("warnbox", `<b>${esc(t("Wrong league: these prices are from {p}, your character plays in {c}.", { p: r.program, c: r.character }))}</b><br>` +
      `${esc(t("Change it on the program's own page: gear wheel, Price check, League, Save. Then close that page and check the price again."))}` +
      `<br><a class="btn small" style="margin-top:8px" href="${esc(r.settings_url)}" target="_blank" rel="noopener noreferrer">${t("Change the league")}</a>`);
  });
  const mods = Promise.resolve(found).then((r) => {
    if (r?.modifiers.length) put("note", `${t("Probably decide the price, tick them below if they are not:")} ` +
      r.modifiers.map((m) => `<b>${esc(m.text)}</b>${m.tier ? ` (T${m.tier}/${m.tiers})` : ""}`).join(", "));
  });
  await Promise.allSettled([league, mods]);   // hints only: the price check works without them
}
// What each worn item carries: resistances and attributes the build would miss with the slot empty
async function loadSlots() {
  if (!S.char || S.slots) return;
  S.slots = { busy: true }; renderSlotNeeds();
  try { S.slots = await call(api("slots")); } catch (e) { S.slots = { error: e.message }; }
  renderSlotNeeds();
}
function renderSlotNeeds() {
  const el = $("slotNeeds"); if (!el) return;
  const d = S.slots;
  let h = `<div class="page-head" style="margin-top:22px"><h1>${t("What a replacement needs")}</h1>` +
    `<span class="sub">${t("Per slot: what the build would miss with the slot empty. A replacement must bring at least this, or another item must make up the gap.")}</span></div>`;
  if (!d || d.busy) { el.innerHTML = h + `<div class="busy-line"><span class="dot busy"></span>${t("Calculating in Path of Building…")}</div>`; return; }
  if (d.error) { el.innerHTML = h + `<div class="panel err">${esc(d.error)}</div>`; return; }
  const now = d.now, rel = (a, b) => (b ? (a / b - 1) * 100 : 0);
  const rows = (d.slots || []).map((s) => {
    if (s.error) return `<tr><td>${esc(t(s.slot))}</td><td colspan="4" class="err">${esc(s.error)}</td></tr>`;
    const w = s.without, needs = [];
    for (const k of ["Fire", "Cold", "Lightning"]) if (w.resistances[k].missing > 0) needs.push(`<span class="neg">${esc(t(k))} +${fmt(w.resistances[k].missing)} %</span>`);
    const chaos = w.resistances.Chaos.missing - now.resistances.Chaos.missing;  // the item's own share
    if (chaos > 0) needs.push(`<span class="neg">${esc(t("Chaos"))} +${fmt(chaos)} %</span>`);
    const attrs = Object.entries(w.attributes).filter(([, v]) => v.missing > 0).map(([a, v]) => `<span class="neg">${esc(t(STAT_NAMES[a] || a))} +${fmt(v.missing)}</span>`);
    return `<tr><td><b>${esc(t(s.slot))}</b><div class="muted" style="font-size:12px">${esc(s.item?.name || "")}</div></td>` +
      `<td>${needs.join(", ") || `<span class="muted">${t("none")}</span>`}</td>` +
      `<td>${attrs.join(", ") || `<span class="muted">${t("none")}</span>`}</td>` +
      `<td class="v">${fmt(w.life - now.life)}</td><td class="v">${pct(rel(w.ehp, now.ehp))}</td><td class="v">${pct(rel(w.dps, now.dps))}</td>` +
      `<td class="v"><button class="btn small" data-tf="${esc(s.slot)}">${t("Trade filter")}</button></td></tr>`;
  }).join("");
  el.innerHTML = h + `<section class="panel"><table class="t"><tr><th>${t("Slot")}</th><th>${t("Resistances needed")}</th><th>${t("Attributes needed")}</th>` +
    `<th class="v">${t("Life")}</th><th class="v">EHP</th><th class="v">DPS</th><th></th></tr>${rows}</table>` +
    `<div class="note">${d.endgame && now.resistances.Chaos.missing > 0 ? `<span class="warn-text">${esc(t("Chaos resistance is {n} % below its maximum, an endgame target: every replacement with chaos resistance helps.", { n: fmt(now.resistances.Chaos.missing) }))}</span> ` : ""}` +
    `${esc(t("Attributes: the replacement's own requirements come on top. Life, EHP and DPS: what the build loses with the slot empty."))}</div></section>` +
    `<div id="tradeFilter"></div>`;
  el.querySelectorAll("[data-tf]").forEach((b) => (b.onclick = () => loadTradeFilter(b.dataset.tf)));
  renderTradeFilter();
}
// Filter values for the player's own trade search (the tool never searches the trade site)
async function loadTradeFilter(slot) {
  S.tf = { slot, busy: true }; renderTradeFilter();
  $("tradeFilter").scrollIntoView({ behavior: "smooth", block: "start" });
  try { S.tf = { slot, ...(await call(api("tradefilter") + "?slot=" + encodeURIComponent(slot))) }; }
  catch (e) { S.tf = { slot, error: e.message }; }
  renderTradeFilter();
}
// Attribute passives that can be switched to cover missing attributes
function swapText(s) {
  const list = s.moves.map((m) => `${fmt(m.points)} × ${t(m.from)} → ${t(m.to)}`).join(", ");
  return s.enough ? t("Usable if you switch attribute passives: {list}", { list }) : t("Switching attribute passives is not enough: {list}", { list });
}
// Mana per second while attacking, and how long the pool lasts
const manaValue = (v, s) => `${v > 0 ? "+" : ""}${fmt(v, 1)}/s, ` + (v < 0 ? t("empty after {s} s", { s: fmt(s, 0) }) : t("never runs out"));
const manaText = (v, s) => `${t("Mana while attacking")}: ${manaValue(v, s)}`;
const manaRaw = (m) => { const b = Math.round((m.regen + m.leech - m.cost) * 10) / 10; return [b, b < 0 ? m.pool / -b : null]; };
// The worn item is the only source of life or mana leech: a swap would end it unnoticed
function leechWarning(x) {
  const v = { rate: fmt(x.per_second, 1) };
  if (x.kind === "mana") return x.in_rune ? t("Only source of mana leech ({rate} per second while hitting): it is in a rune, socket it again.", v)
    : t("Only source of mana leech ({rate} per second while hitting): without this line on the new item it is gone.", v);
  return x.in_rune ? t("Only source of life leech ({rate} per second while hitting): it is in a rune, socket it again.", v)
    : t("Only source of life leech ({rate} per second while hitting): without this line on the new item it is gone.", v);
}
function tradeFilterText(f) {
  const L = [`${t("Trade filter")}: ${t(f.slot)} (${f.item_class})`, ""];
  const r = f.requirements;
  L.push(`${t("Requirements")}: ${t("level")} ≤ ${r.max_level}, Str ≤ ${r.max_strength}, Dex ≤ ${r.max_dexterity}, Int ≤ ${r.max_intelligence}`);
  if (f.minimum_values.length) L.push("", `${t("Minimum values")}:`, ...f.minimum_values.map((x) => `  ${x.stat} ≥ ${fmt(x.min, x.min % 1 ? 1 : 0)}`));
  if (f.keep_from_worn_item.length) L.push("", `${t("Keep from the worn item")}:`, ...f.keep_from_worn_item.map((x) => `  ${x.stat} ≥ ${fmt(x.min, x.min % 1 ? 1 : 0)}`));
  for (const x of f.only_source_of_leech || []) L.push("", leechWarning(x));
  for (const [k, label] of [["weighted_sum_damage", t("by damage")], ["weighted_sum_defence", t("by EHP")]]) {
    if (f[k]?.length) L.push("", `${t("Weighted sum")} (${label}):`, ...f[k].map((x) => `  ${x.stat}  ${t("weight")} ${fmt(x.weight, 2)}`));
  }
  return L.join("\n");
}
function renderTradeFilter() {
  const el = $("tradeFilter"); if (!el) return;
  const f = S.tf;
  if (!f) { el.innerHTML = ""; return; }
  let h = `<div class="page-head" style="margin-top:22px"><h1>${t("Trade filter")}: ${esc(t(f.slot))}</h1>` +
    `<span class="sub">${t("Values for your own search on the trade site. The tool does not search there.")}</span></div>`;
  if (f.busy) { el.innerHTML = h + `<div class="busy-line"><span class="dot busy"></span>${t("Calculating in Path of Building…")}</div>`; return; }
  if (f.error) { el.innerHTML = h + `<div class="panel err">${esc(f.error)}</div>`; return; }
  const n = (v) => fmt(v, v % 1 ? 1 : 0);
  const rows = (list) => `<table class="t">` + list.map((x) => `<tr><td><code>${esc(x.stat)}</code><div class="muted" style="font-size:12px">${esc(t(x.why))}</div></td><td class="v">≥ ${n(x.min)}</td></tr>`).join("") + `</table>`;
  const r = f.requirements;
  h += `<div class="grid"><section class="panel"><h2>${t("Search basics")}</h2><table class="t">` +
    `<tr><td>${t("Item class")}</td><td class="v">${esc(f.item_class || "")}</td></tr>` +
    `<tr><td>${t("Max. level requirement")}</td><td class="v">${r.max_level}</td></tr>` +
    `<tr><td>${t("Max. requirements")}</td><td class="v">Str ${r.max_strength} · Dex ${r.max_dexterity} · Int ${r.max_intelligence}</td></tr></table>` +
    (f.runes_on_worn_item?.length ? `<div class="note">${esc(t("Runes on the worn item come off with it and can be socketed again: {lines}", { lines: f.runes_on_worn_item.join("; ") }))}</div>` : "") +
    (f.attribute_swap ? `<div class="note">${esc(t("Instead of the missing attributes on the item") + ": " + swapText(f.attribute_swap))}</div>` : "") +
    (f.only_source_of_leech || []).map((x) => `<div class="note">${esc(leechWarning(x))}</div>`).join("") +
    `<div class="line" style="margin-top:10px"><button class="btn primary small" id="tfCopy">${t("Copy as text")}</button>` +
    `<a class="btn small" href="https://www.pathofexile.com/trade2" target="_blank" rel="noopener noreferrer">${t("Open the trade site")}</a></div></section>` +
    `<section class="panel" id="tfLink"></section>` +
    `<section class="panel"><h2>${t("Minimum values")}</h2>${f.minimum_values.length ? rows(f.minimum_values) : `<div class="empty">${t("No gap opens with this slot empty.")}</div>`}</section>` +
    (f.keep_from_worn_item.length ? `<section class="panel"><h2>${t("Keep from the worn item")}</h2>${rows(f.keep_from_worn_item)}</section>` : "") +
    [["weighted_sum_damage", t("by damage")], ["weighted_sum_defence", t("by EHP")]].map(([k, label]) => f[k]?.length ?
      `<section class="panel"><h2>${t("Weighted sum")}<span class="sub">${label}</span></h2><table class="t">` +
      f[k].map((x) => `<tr><td><code>${esc(x.stat)}</code><div class="muted" style="font-size:12px">${esc(t("best roll {roll}: {gain}", { roll: x.best_roll, gain: x.gain_at_best_roll }))}</div></td><td class="v">${fmt(x.weight, 2)}</td></tr>`).join("") +
      `</table><div class="note">${t("Weight 1 is the most valuable modifier per point. Set the minimum of the sum yourself.")}` +
      (k === "weighted_sum_defence" && f.left_out_of_weights?.length ? ` ${esc(t("Left out because the main skill already lacks mana: damage taken from mana."))}` : "") + `</div></section>` : "").join("") + `</div>`;
  el.innerHTML = h;
  renderTradeLink();
  $("tfCopy").onclick = async () => { try { await navigator.clipboard.writeText(tradeFilterText(f)); showNotice(t("Filter copied")); } catch {} };
}
// A ready search: a plain link that the player opens; the tool itself never calls the trade site
function renderTradeLink() {
  const el = $("tfLink"), l = S.tf.link;
  if (!l || !l.plain) {
    el.innerHTML = `<h2>${t("Search on the trade site")}</h2><div class="empty">${t(l?.no_league ? "The league is not known yet. Press Reload to import the character from the game." : "No link for this slot.")}</div>`;
    return;
  }
  const x = S.tfRarity && l.rarity || l.plain, n = (v) => fmt(v, v % 1 ? 1 : 0);
  const rows = (list) => `<table class="t">` + list.map((s) => `<tr><td><code>${esc(s.stat)}</code></td><td class="v">≥&nbsp;${n(s.min)}</td></tr>`).join("") + `</table>`;
  el.innerHTML = `<h2>${t("Search on the trade site")}<span class="sub">${esc(l.league)}</span></h2>` +
    (x.minimum.length ? `<div class="muted">${t("Must have")}</div>${rows(x.minimum)}` : "") +
    (x.some_of ? `<div class="muted" style="margin-top:10px">${esc(t(x.some_of.by === "damage" ? "At least {n} of these, for damage" : "At least {n} of these, for EHP", { n: x.some_of.count }))}</div>${rows(x.some_of.stats)}` : "") +
    (x.not_in_link.length ? `<div class="note">${esc(t("Not in the link, set it yourself: {list}", { list: x.not_in_link.join("; ") }))}</div>` : "") +
    `<div class="note">${t("Instant buyout and in person. Life and energy shield: 60 % of the worn item, so that something is found. Everything can be changed on the trade site.")}</div>` +
    (Object.keys(x.attribute_limits).length ? `<div class="note">${esc(t("Attribute limits as on the worn base: {list}. The trade site may hide items that do not need these attributes; delete the limits there to see them.", { list: Object.entries(x.attribute_limits).map(([a, v]) => `${a[0].toUpperCase() + a.slice(1)} ≤ ${v}`).join(", ") }))}</div>` : "") +
    (l.rarity ? `<label class="line" style="margin-top:10px"><input type="checkbox" id="tfRarity"${S.tfRarity ? " checked" : ""}> ${t("With item rarity")}</label>` : "") +
    `<div class="line" style="margin-top:10px"><a class="btn primary small" id="tfOpen" href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${t("Search on the trade site")}</a></div>`;
  if (l.rarity) $("tfRarity").onchange = (e) => { S.tfRarity = e.target.checked; renderTradeLink(); };
}
function renderJewel(r, c) {
  const opts = c.options || [];
  r.innerHTML = `<div class="page-head" style="margin-top:22px"><h1>${esc(c.item?.name)}</h1>` +
      `<span class="sub">${esc(t("jewel sockets, compared on {skill}", { skill: c.mainSkill }))}</span></div>` +
    (c.unsupportedLines?.length ? `<div class="warnbox">${esc(t("PoB does not understand these lines, they are missing from the numbers: {lines}", { lines: c.unsupportedLines.join("; ") }))}</div>` : "") +
    (!opts.length ? `<div class="panel empty">${esc(t("No jewel socket is allocated or within {n} points.", { n: c.maxPoints }))}</div>` :
    `<section class="panel"><table class="t"><tr><th>${t("Socket")}</th><th>${t("Cost")}</th><th class="v">DPS</th><th class="v">EHP</th><th></th></tr>` +
      opts.map((o) => o.error ? `<tr><td>${esc(t("near {notable}", { notable: o.near }))}</td><td colspan="4" class="err">${esc(o.error)}</td></tr>` :
        `<tr><td>${esc(t("near {notable}", { notable: o.near }))}<div class="sub">#${o.nodeId}${o.replaces ? " · " + esc(t("replaces {item}", { item: o.replaces.name })) : ""}</div></td>` +
        `<td>${o.allocated ? t(o.replaces ? "allocated" : "allocated, empty") : t(o.points === 1 ? "{n} point" : "{n} points ", { n: o.points }).trim()}</td>` +
        `<td class="v ${sign(o.dpsPercent)}">${pct(o.dpsPercent)}${!o.allocated && o.jewelDpsPercent !== o.dpsPercent ? `<div class="sub">${t("jewel alone")} ${pct(o.jewelDpsPercent)}</div>` : ""}</td>` +
        `<td class="v ${sign(o.ehpPercent)}">${pct(o.ehpPercent)}</td>` +
        `<td><button class="btn small" data-node="${o.nodeId}">${t("Show in tree")}</button></td></tr>`).join("") +
    `</table><div class="note">${esc(t("Unallocated sockets include the passives on the path to them."))}</div></section>`);
  r.querySelectorAll("[data-node]").forEach((b) => (b.onclick = () => { S.sel = +b.dataset.node; S.focusNode = S.sel; show("tree"); }));
}

async function compareItem() {
  const text = $("itemText").value.trim();
  if (!text) { $("itemText").focus(); return; }
  S.cmpBusy = true; S.cmp = null; renderItems(); setBusy("Comparing the item", true);
  try { S.cmp = await call(api("compare"), { text, slot: $("itemSlot").value }); }
  catch (e) { S.cmp = { error: e.message }; }
  S.cmpBusy = false; setBusy("Comparing the item", false); renderItems();
}

/* ---------- Gems ---------- */
// Supports with a usage condition: PoB counts their bonus as if always active
const usageNote = (x) => x.usageCondition
  ? `<br><span style="color:var(--warn)">${esc(t("PoB counts this bonus as if always active. Gem text (English): {text}", { text: x.usageCondition }))}</span>` : "";

// Supports in use per skill (PoB does not know the number of support sockets; this is a lower bound)
function supportsInUse(skill) {
  const g = (S.ov?.skills || []).find((x) => x.name === skill);
  return g ? g.gems.filter((x) => x.support && x.enabled).length : 0;
}
// These orbs SET a skill gem to 3, 4 or 5 support sockets (5 is the maximum)
const JEWELLER = { 3: "Lesser Jeweller's Orb", 4: "Greater Jeweller's Orb", 5: "Perfect Jeweller's Orb" };
function gemSocketOptions(skill) {
  const n = supportsInUse(skill);
  return Array.from({ length: Math.max(0, 6 - n) }, (_, i) => n + i).map((v) =>
    `<option value="${v}" ${v === (S.gemSockets && S.gemSockets >= n ? S.gemSockets : n) ? "selected" : ""}>${v === n ? t("as now ({n})", { n }) : JEWELLER[v] ? `${v} (${t(JEWELLER[v])})` : v}</option>`).join("");
}
// Mana cost per second of the skill before and after a change (matters when mana runs short)
const manaNote = (g, x) => (g.manaPerSecond != null && x.manaPerSecond != null && Math.abs(x.manaPerSecond - g.manaPerSecond) >= 0.5)
  ? ` · ${esc(t("mana {a} → {b}/s", { a: fmt(g.manaPerSecond, 1), b: fmt(x.manaPerSecond, 1) }) + (x.mana?.cost ? ` (${manaValue(...manaRaw(x.mana))})` : ""))}` : "";
// Gem text PoB does not calculate (unmappedStats from the Lua side)
const ncText = (nc) => ((nc.lines || []).filter((l) => l.trim()).join("; ") || (nc.ids || []).join(", "));
function manaPanel(g) {
  return (g.manaFixes && !g.manaFixes.error && (g.manaFixes.options || []).length ? `<section class="panel"><h2>${t("Mana is short")}<span class="sub">${esc(t("{skill}: balance {b}/s, {s} spirit free", { skill: g.manaFixes.mainSkill, b: fmt(g.manaFixes.balance, 1), s: fmt(g.manaFixes.spiritFree) }))}</span></h2>` +
        `<div class="note" style="margin:0 0 8px">${t("Each support tried alone in every skill it fits: in a free socket, or instead of the support whose loss hurts the least.")}</div><div class="rows">` +
        g.manaFixes.options.map((x) => {
          const parts = [];
          if (x.regenerationChange) parts.push(t("regeneration {v}/s", { v: fmt(x.regenerationChange, 1) }));
          if (x.costChange) parts.push(t("cost {v}/s", { v: fmt(x.costChange, 1) }));
          if (x.leechWhileHittingChange) parts.push(t("leech {v}/s while hitting", { v: fmt(x.leechWhileHittingChange, 1) }));
          if (x.lifeCostPerSecondChange) parts.push(t("pays {v} life/s instead", { v: fmt(x.lifeCostPerSecondChange, 1) }));
          if (x.drainsLife) parts.push(t("more than your life regeneration"));
          return `<div class="row"><span class="n">${esc(x.support)} <span class="muted">${esc(t("in {skill}", { skill: x.inSkill }))}</span></span>` +
            `<span class="v ${x.drainsLife ? "neg" : x.lifeCostPerSecondChange ? "warn-text" : "pos"}">${esc(parts.join(" · "))}</span>` +
            `<span class="d">${t("tier {n}", { n: x.tier })} · ${esc(t("{n} spirit left", { n: fmt(x.spiritLeft) }))} · ${esc(t("{n} supports in use", { n: x.usedSupports }))}` +
            (x.usedSupports >= 5 ? ` · ${esc(t("no further socket possible"))}` : JEWELLER[x.usedSupports + 1] ? ` · ${esc(t("socket {n}: a {orb}, if not free yet", { n: x.usedSupports + 1, orb: t(JEWELLER[x.usedSupports + 1]) }))}` : "") +
            (x.orSwap ? ` · ${esc(t("without a free socket: replaces {gem}, damage {d}", { gem: x.orSwap.replaces, d: pct(x.orSwap.dpsPercent) }))}` : "") + `</span></div>`;
        }).join("") + `</div></section>` : "");
}
// A skill without damage: what its supports apply to, and every support PoB allows, by part of the skill
function utilityPanel(g) {
  const parts = {};
  (g.allowedSupports || []).forEach((a) => (a.appliesTo || []).forEach((p) => (parts[p] = parts[p] || []).push(a)));
  return `<section class="panel" style="margin-bottom:14px"><h2>${esc(g.skill)}<span class="sub">${t("deals no damage in PoB")}</span></h2>` +
    `<div class="note" style="margin:0 0 8px">${t("PoB cannot rate supports for it by damage. Here is what PoB allows; read the gem texts and decide in game.")}</div>` +
    `<div class="rows">` + (g.currentSupports || []).map((c) => `<div class="row"><span class="n">${esc(c.name)}</span>` +
      `<span class="v ${c.appliesTo.length ? "muted" : "neg"}" style="font-family:var(--ui)">${c.appliesTo.length ? esc(t("applies to {part}", { part: c.appliesTo.join(", ") })) : t("PoB applies it to nothing here")}</span></div>`).join("") + `</div>` +
    Object.entries(parts).map(([p, list]) => `<details style="margin-top:10px"><summary>${esc(t("Allowed for {part} ({n})", { part: p, n: list.length }))}</summary><div class="rows">` +
      list.map((a) => `<div class="row"><span class="n">${esc(a.name)} <span class="muted">${t("tier {n}", { n: a.tier })}</span></span><span class="d">${esc(a.description || "")}</span></div>`).join("") +
      `</div></details>`).join("") + `</section>`;
}
function renderGems() {
  const el = $("view-gems"), o = S.ov;
  // Damage skills first (strongest on top), then skills without damage (buffs, marks, banners)
  const dmg = o && !o.error ? Object.entries(o.dps || {}).sort((a, b) => b[1].dps - a[1].dps).map(([n]) => n) : [];
  const names = dmg.concat(o && !o.error ? (o.skills || []).map((x) => x.name).filter((n, i, a) => !dmg.includes(n) && a.indexOf(n) === i) : []);
  const cur = S.gemSkill || $("gemSkill")?.value || o?.main_damage_skill || names[0] || "";
  let html = `<div class="page-head"><h1>${t("Support gems")}</h1><span class="sub">${t("Rated by the skill's damage in Path of Building.")}</span></div>` +
    `<div class="panel" style="margin-bottom:14px"><div class="form"><div class="line">` +
    `<label>${t("Skill")} <select id="gemSkill">${names.map((n) => `<option ${n === cur ? "selected" : ""}>${esc(n)}</option>`).join("")}</select></label>` +
    `<label>${t("Gem tiers")} <select id="gemTier">${[0, 1, 2, 3, 4, 5, 6, 7, 8, 9].map((n) => `<option value="${n}" ${n === (S.gemTier || 0) ? "selected" : ""}>${n ? t("up to tier {n}", { n }) : t("All tiers")}</option>`).join("")}</select></label>` +
    `<label>${t("Support sockets")} <select id="gemSockets">${gemSocketOptions(cur)}</select></label>` +
    `<button class="btn primary" id="gemGo" style="align-self:end" ${S.gemsBusy ? "disabled" : ""}>${t("Calculate")}</button>` +
    `<span class="sub" style="align-self:end;padding-bottom:8px">${t("Takes about half a minute.")}</span></div></div></div>`;
  const g = S.gems;
  if (S.gemsBusy) html += `<div class="busy-line"><span class="dot busy"></span>${t("Trying every compatible support in Path of Building…")}</div>`;
  else if (g?.noDamage) html += utilityPanel(g) + (g.manaFixes ? `<div style="margin-top:14px">${manaPanel(g)}</div>` : "");
  else if (g?.error) html += `<div class="panel err">${esc(g.error)}</div>` + (g.manaFixes ? `<div style="margin-top:14px">${manaPanel(g)}</div>` : "");
  else if (g) {
    const swaps = (g.bestSwaps || []).filter((x) => x.dpsPercent > 0);
    const combo = g.bestCombination;
    if (combo) html += `<section class="panel" style="margin-bottom:14px"><h2>${t("Best combination")}<span class="sub">${esc(t("{n} more sockets", { n: combo.extraSockets }))}</span></h2>` +
      `<div class="hero"><div class="value ${sign(combo.dpsPercentTotal)}" style="font-size:36px">${pct(combo.dpsPercentTotal)}<small>${esc(g.skill)} DPS</small></div></div>` +
      (combo.removed.length ? `<div class="fact"><span class="dot warn"></span>${esc(t("Out first (adds no damage): {list}", { list: combo.removed.join(", ") }))}</div>` : "") +
      `<div class="rows">` + combo.steps.map((st, i) => `<div class="row"><span class="n">${i + 1}. ${esc(st.add)}</span><span class="v pos">${pct(st.dpsPercentTotal)}</span>` +
        `<span class="d">${t("tier {n}", { n: st.tier })} · ${t("in total so far")}${usageNote(st)}</span></div>`).join("") + `</div>` +
      `<div class="note">${t("Calculated together: each support on top of the ones before it. PoB does not know how many sockets your gem has.")}</div></section>`;
    html += `<div class="grid same-height">` +   // fixed order: current supports, swaps, additions; then settings
      `<section class="panel"><h2>${t("Current supports")}<span class="sub">${esc(g.skill)} · ${fmt(g.dps)} DPS</span></h2><div class="rows">` +
        (g.currentSupports || []).map((x) => `<div class="row"><span class="n">${esc(x.name)}</span><span class="v ${x.notCalculated ? "muted" : Math.abs(x.dpsPercentIfRemoved) < 0.05 ? "warn-text" : ""}">${fmt(-x.dpsPercentIfRemoved, 1)}\u202f%</span><span class="d">${x.notCalculated ? esc(t("incomplete: PoB does not calculate {what}", { what: ncText(x.notCalculated) })) : Math.abs(x.dpsPercentIfRemoved) < 0.05 ? t("adds no damage in PoB") : t("of the damage is lost without it")}</span></div>`).join("") + `</div></section>` +
      `<section class="panel"><h2>${t("Best swaps")}</h2><div class="rows">` +
        (swaps.length ? swaps.map((x) => `<div class="row"><span class="n">${esc(x.add)} <span class="muted">${esc(t("for {gem}", { gem: x.remove }))}</span></span>` +
          `<span class="v ${x.usageCondition || x.removedNotCalculated ? "muted" : "pos"}">${x.usageCondition ? t("up to ") : ""}${pct(x.dpsPercent)}</span><span class="d">${t("tier {n}", { n: x.tier })}${manaNote(g, x)}${usageNote(x)}${x.removedNotCalculated ? ` · ${esc(t("loses what PoB does not calculate: {what}", { what: ncText(x.removedNotCalculated) }))}` : ""}</span></div>`).join("")
          : `<div class="empty">${t("No swap gains damage.")}</div>`) + `</div></section>` +
      `<section class="panel"><h2>${t("Add if you have a free socket")}</h2><div class="rows">` +
        (g.bestToAdd || []).map((x) => `<div class="row"><span class="n">${esc(x.name)}</span><span class="v ${x.usageCondition ? "muted" : "pos"}">${x.usageCondition ? t("up to ") : ""}${pct(x.dpsPercentIfAdded)}</span>` +
          `<span class="d">${t("tier {n}", { n: x.tier })}${manaNote(g, x)}${x.replacesSameFamily ? ` · ${esc(t("same family as {gem}", { gem: x.replacesSameFamily }))}` : ""}${x.usedInOtherSkills ? ` · ${esc(t("lineage, used in {list}", { list: x.usedInOtherSkills.join(", ") }))}` : ""}${usageNote(x)}</span></div>`).join("") + `</div></section>` +
      ((g.config || []).length ? `<section class="panel"><h2>${t("PoB calculates with these settings")}</h2><div class="note" style="margin:0 0 8px">${t("From the build's Configuration tab. Change them in PoB if they do not match how you play.")}</div><div class="rows">` +
        g.config.map((c) => `<div class="row"><span class="n">${esc(c.label)}` +
          (c.setByAssistant ? `<div class="note" style="margin:2px 0 0">${esc(t("Set by the assistant: {crit} % crit chance at {hits} hits per second, so a 4-second gap without a crit happens only {none} % of the time. PoB would otherwise count bonuses for 'no Critical Hit recently'.", { crit: c.setByAssistant.critChance, hits: c.setByAssistant.hitsPerSecond, none: c.setByAssistant.noCritIn4sPercent }))}</div>` : "") +
          `</span><span class="v muted" style="font-family:var(--ui)">${esc(String(c.value).split("\n")[0])}</span></div>`).join("") + `</div></section>` : "") +
      manaPanel(g) +
      ((g.unverifiedAvailability || []).length ? `<section class="panel"><h2>${t("Check in game first")}</h2>` +
        `<div class="warnbox">${t("These gems have no tier in PoB's data. Some no longer exist in the live game (e.g. Bleed I–IV), others only drop. Look for them in the Gemcutting window before planning with them.")}</div><div class="rows">` +
        g.unverifiedAvailability.map((x) => `<div class="row"><span class="n">${esc(x.name)}</span><span class="v muted">${pct(x.dpsPercentIfAdded)}</span></div>`).join("") + `</div></section>` : "") +
      `</div>`;
  } else html += `<div class="empty">${t("Pick a skill and press Calculate.")}</div>`;
  el.innerHTML = html;
  $("gemGo").onclick = loadGems;
  $("gemSkill").onchange = () => { S.gemSkill = $("gemSkill").value; S.gemSockets = 0; $("gemSockets").innerHTML = gemSocketOptions(S.gemSkill); };
}
async function loadGems() {
  const skill = $("gemSkill").value;
  S.gemTier = Number($("gemTier").value) || 0;  // read before the view is drawn again
  S.gemSkill = skill;
  S.gemSockets = Number($("gemSockets").value) || 0;
  const extra = Math.max(0, S.gemSockets - supportsInUse(skill));
  S.gemsBusy = true; renderGems(); setBusy("Rating support gems", true);
  try { S.gems = await call(api("gems") + "?skill=" + encodeURIComponent(skill) + "&maxTier=" + S.gemTier + "&extra=" + extra); }
  catch (e) { S.gems = { error: e.message }; }
  S.gemsBusy = false; setBusy("Rating support gems", false);
  if (S.view === "gems") renderGems();
}

/* ---------- Plan ---------- */
async function loadPlan() {
  if (!S.char) return;  // no character chosen yet (the view is restored before the list has loaded)
  try { S.plan = await call(api("plan")); } catch (e) { S.plan = { error: e.message }; }
  if (S.view === "plan") renderPlan();
}
async function planOp(op, args) {
  try { const r = await call(api("plan"), { op, ...args }); S.plan = r.plan; }
  catch (e) { alert(e.message); }
  renderPlan();
}
// Reasons to look at an entry again (checked against the current build on the server)
function planChecks(e) {
  const words = (c) => {
    if (c.kind === "doneButStillThere") return t("Marked done, but {slot} still holds {item}.", { slot: t(c.slot), item: c.item });
    if (c.kind === "itemReplaced") return t("{item} is no longer in {slot}: already done, or still needed?", { item: c.item, slot: t(c.slot) });
    if (c.kind === "targetReached") return t("Target reached: {stat} {cur} of {target}. Mark it done?", { stat: statName(c.stat), cur: fmt(c.current), target: fmt(c.target) });
    if (c.kind === "targetNotReached") return t("Marked done, but {stat} is {cur} of {target}.", { stat: statName(c.stat), cur: fmt(c.current), target: fmt(c.target) });
    if (c.kind === "buildChanged") return t("The build has changed since this entry was added ({what}). Its gain was calculated before; recalculate it.",
      { what: c.changed.map((k) => t(k === "level" ? "Level" : "passive points")).concat(c.slots.map((x) => t(x))).join(", ") });
    return c.text;
  };
  return (e.checks || []).length ? `<div class="checks">` + e.checks.map((c) => `<div class="fact"><span class="dot warn"></span><span>${esc(words(c))}</span></div>`).join("") + `</div>` : "";
}
function planEntry(e, i, done) {
  const p = e.progress;
  const prog = p && !p.error ? `<div class="progress"><span class="track"><span class="fill ${p.reached ? "ok" : ""}" style="width:${Math.max(0, Math.min(100, (p.current / p.target) * 100))}%"></span></span>` +
    `<span>${esc(t("{stat} {cur} of {target}", { stat: statName(e.stat), cur: fmt(p.current), target: fmt(p.target) }))}${p.reached ? t(" · reached") : ""}</span></div>` : "";
  const c = e.calculation;
  const calc = c ? `<div class="meta">${esc(t("Calculated {date} against the current build ({item}): ", { date: c.at.slice(0, 10), item: c.test_item || "" }))}` +
    `<b class="${sign(c.dpsPercent)}">${pct(c.dpsPercent)} DPS</b> · <b class="${sign(c.ehpPercent)}">${pct(c.ehpPercent)} EHP</b>` +
    (c.resistancesAfter ? ` · ${esc(t("res after: {r}", { r: ["Fire", "Cold", "Lightning", "Chaos"].filter((k) => c.resistancesAfter[k] != null).map((k) => `${t(k)} ${c.resistancesAfter[k]}`).join(" / ") }))}` : "") +
    (c.attributesMet === false ? ` · <span class="neg">${esc(t("attributes missing: {a}", { a: Object.entries(c.missingAttributes || {}).map(([k, v]) => `${k} ${v}`).join(", ") }))}</span>` : "") + `</div>` : "";
  const meta = [e.gain && `${c ? t("Older note: ") : t("Gain: ")}<b>${esc(e.gain)}</b>`, e.reason && esc(e.reason)].filter(Boolean).join(" · ");
  return `<div class="plan-entry"><span class="no">${done ? "" : i + 1}</span>` +
    `<div class="tt">${esc(e.title)}${e.slot ? `<span class="sub">${esc(t(e.slot))}</span>` : ""}</div>` +
    `<div class="acts">${done ? `<button class="btn small" data-op="open" data-id="${e.id}">${t("Reopen")}</button>` :
      `<button class="btn small" data-op="up" data-id="${e.id}" title="${t("Move up")}" ${i === 0 ? "disabled" : ""}>↑</button>` +
      `<button class="btn small" data-op="down" data-id="${e.id}" title="${t("Move down")}">↓</button>` +
      (e.test_item && e.slot ? `<button class="btn small" data-op="recalc" data-id="${e.id}">${t("Recalculate")}</button>` : "") +
      `<button class="btn small" data-op="done" data-id="${e.id}">${t("Done")}</button>`}` +
      `<button class="btn small ghost danger-text" data-op="remove" data-id="${e.id}" title="${t("Delete")}">${t("Delete")}</button></div>` +
    calc + (meta ? `<div class="meta">${meta}</div>` : "") + prog + planChecks(e) +
    ((e.search_hints || []).length ? `<details><summary>${t("Search hints ({n})", { n: e.search_hints.length })}</summary><ul>${e.search_hints.map((h) => `<li>${esc(h)}</li>`).join("")}</ul></details>` : "") +
    `</div>`;
}
function renderPlan() {
  const el = $("view-plan"), p = S.plan;
  if (!p) { el.innerHTML = `<div class="msg">${t("Loading the plan…")}</div>`; return; }
  if (p.error) { el.innerHTML = `<div class="msg err">${esc(p.error)}</div>`; return; }
  el.innerHTML = `<div class="page-head"><h1>${t("Upgrade plan")}</h1><span class="sub">${t("{n} open · targets are checked against the current build", { n: p.open.length })}</span></div>` +
    `<section class="panel">${p.open.length ? p.open.map((e, i) => planEntry(e, i, false)).join("") :
      `<div class="empty">${t("No plan yet. Ask the assistant to compare items or passives, then tell it what to add, or add an entry below.")}</div>`}</section>` +
    `<details class="panel" style="margin-top:14px"><summary style="cursor:pointer">${t("Add an entry")}</summary><div class="form" style="margin-top:12px">` +
      `<div class="line"><label style="flex:2 1 220px">${t("Title")} <input type="text" id="pTitle"></label>` +
      `<label style="flex:1 1 140px">${t("Slot")} <select id="pSlot"><option value="">–</option>${SLOTS.slice(1).map((s) => `<option value="${s}">${t(s)}</option>`).join("")}</select></label></div>` +
      `<div class="line"><label style="flex:1 1 220px">${t("Gain")} <input type="text" id="pGain" placeholder="${t("e.g. +14 % DPS (from a comparison)")}"></label>` +
      `<label style="flex:1 1 220px">${t("Why")} <input type="text" id="pReason"></label></div>` +
      `<div class="line"><button class="btn primary" id="pAdd">${t("Add to plan")}</button></div></div></details>` +
    (p.done.length ? `<details class="panel done-list" style="margin-top:14px"><summary style="cursor:pointer">${t("Done ({n})", { n: p.done.length })}</summary>${p.done.map((e) => planEntry(e, 0, true)).join("")}</details>` : "");
  $("pAdd").onclick = () => {
    const title = $("pTitle").value.trim();
    if (!title) { $("pTitle").focus(); return; }
    planOp("add_plan_entry", { title, slot: $("pSlot").value, gain: $("pGain").value.trim(), reason: $("pReason").value.trim() });
  };
  el.querySelectorAll("[data-op]").forEach((b) => (b.onclick = () => {
    const id = +b.dataset.id, idx = p.open.findIndex((e) => e.id === id);
    const op = b.dataset.op;
    if (op === "recalc") { b.disabled = true; b.textContent = t("Calculating…"); planOp("recalculate_plan_entry", { id }); }
    if (op === "done") planOp("update_plan_entry", { id, status: "done" });
    if (op === "open") planOp("update_plan_entry", { id, status: "open" });
    if (op === "up") planOp("update_plan_entry", { id, position: idx });
    if (op === "down") planOp("update_plan_entry", { id, position: idx + 2 });
    if (op === "remove") {
      const e = [...p.open, ...p.done].find((x) => x.id === id);
      if (confirm(t("Delete “{title}” from the plan? This cannot be undone.", { title: e?.title }))) planOp("remove_plan_entry", { id });
    }
  }));
}

/* ---------- Quests: progress as PoB models it (stored per character, laid over the build) ---------- */
async function loadQuests() {
  if (!S.char) return;
  try { S.quests = await call(api("quests")); } catch (e) { S.quests = { error: e.message }; }
  if (S.view === "quests") renderQuests();
}
async function saveQuest(values) {
  setBusy("Saving quest progress", true);
  try {
    S.quests = await call(api("quests"), { values });
    S.buildVer = null;   // this page already shows the change
    // Every number depends on these settings: reload the build and drop results calculated before
    Object.assign(S, { ps: null, gems: null, cmp: null, nodeEval: {} });
    S.ov = await call(api("overview"));
    renderStatus();
  } catch (e) { S.error = e.message; }
  setBusy("Saving quest progress", false);
  if (S.view === "quests") renderQuests();
}
function renderQuests() {
  const el = $("view-quests"), q = S.quests;
  if (!q) { el.innerHTML = `<div class="msg">${t("Loading…")}</div>`; return; }
  if (q.error) { el.innerHTML = `<div class="msg err">${esc(q.error)}</div>`; return; }
  const acts = [...new Set(q.quests.map((x) => x.act))];
  const optText = (o) => (o === "None" ? t("Not done / nothing chosen") : o.replace(/\s*\n\s*/g, ", "));
  el.innerHTML = `<div class="page-head"><h1>${t("Quests")}</h1><span class="sub">${t("Quest rewards and the act change the numbers everywhere in the tool.")}</span></div>` +
    (q.fromTree ? `<div class="note" style="margin:0 4px 12px">${t("Quest rewards come from the character import, exactly as you have them in game. Only the act penalty is set here.")}</div>` :
     q.pobQuests === false ? `<div class="warnbox">${t("This Path of Building version has no quest data of its own. The tool applies the rewards of acts 1 to 4 itself.")}</div>` : "") +
    `<div class="grid masonry">` +
    `<section class="panel"><h2>${t("Current act")}</h2>` +
      `<div class="quest pick"><div class="n">${t("Elemental resistance penalty")}</div>` +
      `<select data-var="resistancePenalty">${q.penalty.options.map((o) => `<option value="${o.value}" ${o.value === q.penalty.value ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select></div>` +
      `<div class="note">${t("Compare your resistances in game with the overview. In 1.0, Act 5 applied −50 % in game, while PoB lists −40 %.")}</div></section>` +
    acts.map((a) => `<section class="panel"><h2>${a === 0 ? t("From the game") : a === 99 ? t("Endgame") : t("Act {n}", { n: a })}</h2>` +
      (a > 4 ? `<div class="note" style="margin:0 0 6px">${t("PoE2 1.0 quest list (PoB's own list is outdated after Act 4).")}</div>` : "") +
      q.quests.filter((x) => x.act === a).map((x) => x.type === "check"
        ? `<label class="quest"><span class="n">${esc(x.area)}${x.info ? " · " + esc(x.info) : ""}</span><span class="d">${esc((x.stat || "").replace(/\s*\n\s*/g, ", "))}</span>` +
          `<span class="switch"><input type="checkbox" data-var="${esc(x.var)}" ${x.value ? "checked" : ""} ${x.readonly ? "disabled" : ""}><span></span></span></label>`
        : `<div class="quest pick"><div class="n">${esc(x.area)} · ${esc(x.info)}</div>` +
          `<select data-var="${esc(x.var)}">${x.options.map((o) => `<option value="${esc(o)}" ${o === x.value ? "selected" : ""}>${esc(optText(o))}</option>`).join("")}</select></div>`
      ).join("") + `</section>`).join("") +
    `</div>`;
  el.querySelectorAll("[data-var]").forEach((inp) => (inp.onchange = () => {
    const v = inp.type === "checkbox" ? inp.checked : inp.dataset.var === "resistancePenalty" ? Number(inp.value) : inp.value;
    saveQuest({ [inp.dataset.var]: v });
  }));
}

/* Crafting omens and what they do. Effect texts from poe2db.tw/us/Omen (read 2026-12-19); each one
   changes the next use of one currency while the omen is in the inventory. PoB has no omen data. */
const OMENS = [
  ["Omen of Whittling", "Chaos Orb", "your next Chaos Orb will remove the lowest level modifier", "Nächster Chaos Orb entfernt den Mod mit dem niedrigsten Level"],
  ["Omen of Sinistral Erasure", "Chaos Orb", "your next Chaos Orb will remove only prefix modifiers", "Nächster Chaos Orb entfernt nur Prefixe"],
  ["Omen of Dextral Erasure", "Chaos Orb", "your next Chaos Orb will remove only suffix modifiers", "Nächster Chaos Orb entfernt nur Suffixe"],
  ["Omen of Sinistral Alchemy", "Orb of Alchemy", "your next Orb of Alchemy will result in the maximum number of prefix modifiers", "Nächster Orb of Alchemy ergibt die größtmögliche Zahl an Prefixen"],
  ["Omen of Dextral Alchemy", "Orb of Alchemy", "your next Orb of Alchemy will result in the maximum number of suffix modifiers", "Nächster Orb of Alchemy ergibt die größtmögliche Zahl an Suffixen"],
  ["Omen of Sinistral Coronation", "Regal Orb", "your next Regal Orb will add only prefix modifiers", "Nächster Regal Orb fügt nur Prefixe hinzu"],
  ["Omen of Dextral Coronation", "Regal Orb", "your next Regal Orb will add only suffix modifiers", "Nächster Regal Orb fügt nur Suffixe hinzu"],
  ["Omen of Homogenising Coronation", "Regal Orb", "your next Regal Orb will add a Modifier of the same type as an existing Modifier on the Item", "Nächster Regal Orb fügt einen Mod desselben Typs wie ein vorhandener hinzu"],
  ["Omen of Greater Exaltation", "Exalted Orb", "your next Exalted Orb will add two random modifiers", "Nächster Exalted Orb fügt zwei zufällige Mods hinzu"],
  ["Omen of Sinistral Exaltation", "Exalted Orb", "your next Exalted Orb will add only prefix modifiers", "Nächster Exalted Orb fügt nur Prefixe hinzu"],
  ["Omen of Dextral Exaltation", "Exalted Orb", "your next Exalted Orb will add only suffix modifiers", "Nächster Exalted Orb fügt nur Suffixe hinzu"],
  ["Omen of Homogenising Exaltation", "Exalted Orb", "your next Exalted Orb will add a Modifier of the same type as an existing Modifier on the Item", "Nächster Exalted Orb fügt einen Mod desselben Typs wie ein vorhandener hinzu"],
  ["Omen of Catalysing Exaltation", "Exalted Orb", "your next Exalted Orb will consume all Catalyst Quality to increase the chance of the corresponding type of Modifier", "Nächster Exalted Orb verbraucht die Katalysator-Qualität und erhöht die Chance auf den passenden Mod-Typ"],
  ["Omen of Greater Annulment", "Orb of Annulment", "your next Orb of Annulment will remove two modifiers", "Nächster Orb of Annulment entfernt zwei Mods"],
  ["Omen of Sinistral Annulment", "Orb of Annulment", "your next Orb of Annulment will remove only prefix modifiers", "Nächster Orb of Annulment entfernt nur Prefixe"],
  ["Omen of Dextral Annulment", "Orb of Annulment", "your next Orb of Annulment will remove only suffix modifiers", "Nächster Orb of Annulment entfernt nur Suffixe"],
  ["Omen of Light", "Orb of Annulment", "your next Orb of Annulment will remove only Desecrated modifiers", "Nächster Orb of Annulment entfernt nur Desecrated-Mods"],
  ["Omen of the Blessed", "Divine Orb", "your next Divine Orb will only reroll Implicit Modifiers", "Nächster Divine Orb würfelt nur die impliziten Mods neu"],
  ["Omen of Sanctification", "Divine Orb", "your next Divine Orb used on a Rare item will Sanctify it", "Nächster Divine Orb auf einem seltenen Item macht es Sanctified"],
  ["Omen of Corruption", "Vaal Orb", "your next Vaal Orb will always result in change", "Nächster Vaal Orb verändert das Item immer"],
  ["Omen of Chance", "Orb of Chance", "your next Orb of Chance will not destroy the Item", "Nächster Orb of Chance zerstört das Item nicht"],
  ["Omen of the Ancients", "Orb of Chance", "your next Orb of Chance will upgrade the Item to a random Unique of the same Item Class", "Nächster Orb of Chance macht das Item zu einem zufälligen Unique derselben Klasse"],
  ["Omen of Sinistral Crystallisation", "Essence", "your next Alloy, Perfect or Corrupted Essence will remove only Prefix modifiers", "Nächste Alloy-, Perfect- oder Corrupted-Essenz entfernt nur Prefixe"],
  ["Omen of Dextral Crystallisation", "Essence", "your next Alloy, Perfect or Corrupted Essence will remove only Suffix modifiers", "Nächste Alloy-, Perfect- oder Corrupted-Essenz entfernt nur Suffixe"],
  ["Omen of Sinistral Necromancy", "Desecration", "your next Desecration attempt will add only prefix modifiers", "Nächste Desecration fügt nur Prefixe hinzu"],
  ["Omen of Dextral Necromancy", "Desecration", "your next Desecration attempt will add only suffix modifiers", "Nächste Desecration fügt nur Suffixe hinzu"],
  ["Omen of the Sovereign", "Desecration", "your next Weapon or Jewellery Desecration attempt will guarantee a random Ulaman modifier", "Nächste Desecration auf Waffe oder Schmuck garantiert einen Ulaman-Mod"],
  ["Omen of the Liege", "Desecration", "your next Weapon or Jewellery Desecration attempt will guarantee a random Amanamu modifier", "Nächste Desecration auf Waffe oder Schmuck garantiert einen Amanamu-Mod"],
  ["Omen of the Blackblooded", "Desecration", "your next Weapon or Jewellery Desecration attempt will guarantee a random Kurgal modifier", "Nächste Desecration auf Waffe oder Schmuck garantiert einen Kurgal-Mod"],
  ["Omen of Abyssal Echoes", "Desecration", "the next time you reveal Desecrated modifiers you can reroll the options once", "Beim nächsten Aufdecken von Desecrated-Mods kannst du die Auswahl einmal neu würfeln"],
  ["Omen of Putrefaction", "Desecration", "your next Desecration attempt will replace all modifiers on the item (up to 6 unrevealed modifiers; the item becomes corrupted)", "Nächste Desecration ersetzt alle Mods (bis zu 6 unaufgedeckte, das Item wird corrupted)"],
].map(([name, currency, en, de]) => ({ name, currency, en, de }));
const omen = (name) => OMENS.find((o) => o.name === name);
const omenText = (o) => (LANG === "de" ? o.de : o.en);

// Omens that fit the item as it is now: which side still has room, what could be removed
function omenHints(prefixes, suffixes, limit, hasDesecrated) {
  const freeP = limit - prefixes, freeS = limit - suffixes, n = prefixes + suffixes, out = [];
  const add = (name, why) => out.push({ o: omen(name), why });
  if (n === 0) {
    add("Omen of Sinistral Alchemy", t("Start with as many prefixes as possible"));
    add("Omen of Dextral Alchemy", t("Start with as many suffixes as possible"));
  }
  if (freeP > 0 && freeS === 0) add("Omen of Sinistral Exaltation", t("Your suffixes are full: the next Exalted Orb can only hit a free prefix"));
  if (freeS > 0 && freeP === 0) add("Omen of Dextral Exaltation", t("Your prefixes are full: the next Exalted Orb can only hit a free suffix"));
  if (freeP > 0 && freeS > 0 && n > 0) {
    add("Omen of Sinistral Exaltation", t("Aim the next Exalted Orb at a prefix"));
    add("Omen of Dextral Exaltation", t("Aim the next Exalted Orb at a suffix"));
  }
  if (freeP + freeS >= 2 && n > 0) add("Omen of Greater Exaltation", t("Two free modifier slots: two modifiers with one Exalted Orb"));
  if (hasDesecrated) add("Omen of Light", t("Removes only the desecrated modifier, the others stay"));
  if (prefixes > 0 && suffixes > 0) {
    add("Omen of Sinistral Annulment", t("To remove a bad prefix without touching the suffixes"));
    add("Omen of Dextral Annulment", t("To remove a bad suffix without touching the prefixes"));
  }
  if (n > 0) add("Omen of Whittling", t("A Chaos Orb then replaces the lowest level modifier"));
  return out;
}

/* ---------- Crafting: build an item from PoB's modifier data, see what each modifier is worth ---------- */
const CRAFT_SORTS = [
  ["DPS", "Main skill damage"], ["TotalEHP", "EHP"], ["Life", "Life"], ["EnergyShield", "Energy shield"], ["Mana", "Mana"],
  ["Spirit", "Spirit"], ["FireResist", "Fire"], ["ColdResist", "Cold"], ["LightningResist", "Lightning"], ["ChaosResist", "Chaos"],
  ["Evasion", "Evasion"], ["Armour", "Armour"], ["Str", "Strength"], ["Dex", "Dexterity"], ["Int", "Intelligence"], ["MovementSpeed", "Move speed"],
];
// Values of a flask or charm itself
const CRAFT_OWN = {
  Flask: [["FlaskLife", "Life recovered"], ["FlaskMana", "Mana recovered"], ["FlaskDuration", "Recovery duration"], ["InstantPercent", "Instant recovery"],
    ["Charges", "Maximum charges"], ["ChargesUsed", "Charges per use"], ["ItemEffect", "Effect"]],
  Charm: [["CharmDuration", "Charm duration"], ["Charges", "Maximum charges"], ["ChargesUsed", "Charges per use"], ["ItemEffect", "Effect"]],
};
const LOWER_IS_BETTER = new Set(["ChargesUsed", "FlaskDuration"]);
const CR = { bases: null, type: "", base: "", ilvl: 82, roll: 1, mods: [], data: null, ev: null, busy: false, sort: "DPS", src: "all", q: "", seq: 0, socket: "auto", sockets: null, runes: [] };

async function loadCraft() {
  if (!S.char) return;
  if (!CR.bases) {
    try { CR.bases = (await call(api("craft/bases"))).bases; } catch (e) { CR.bases = []; CR.error = e.message; }
    if (!CR.type && CR.bases.length) { CR.type = "Dagger"; pickCraftBase(); return; }
  }
  renderCraft();
}
// Highest base of the chosen class that the character can use now (falls back to the first one)
function pickCraftBase() {
  const list = CR.bases.filter((b) => b.type === CR.type);
  if (CR.type === "Flask" || CR.type === "Charm") {
    // Life flask by default; sorted by what the item is for
    const ok = list.filter((b) => b.level <= (S.ov?.level || 100) && (CR.type !== "Flask" || b.subType === "Life"));
    CR.base = (ok.length ? ok[ok.length - 1] : list[0])?.name || "";
    CR.sort = CR.type === "Flask" ? "FlaskLife" : "TotalEHP";
    CR.mods = []; CR.data = null; CR.ev = null;
    return craftLoad();
  }
  if (CR.type === "Jewel") {
    // The jewel of the character's highest attribute (Ruby: Str, Emerald: Dex, Sapphire: Int)
    const st = S.ov?.stats || {};
    const top = [["Ruby", st.Str || 0], ["Emerald", st.Dex || 0], ["Sapphire", st.Int || 0]].sort((x, y) => y[1] - x[1])[0][0];
    CR.base = list.some((b) => b.name === top) ? top : list[0]?.name || "";
    CR.mods = []; CR.data = null; CR.ev = null;
    return craftLoad();
  }
  const lvl = S.ov?.level || 100;
  const ok = list.filter((b) => b.level <= lvl);
  CR.base = (ok.length ? ok[ok.length - 1] : list[0])?.name || "";
  CR.mods = []; CR.data = null; CR.ev = null;
  craftLoad();
}
async function craftLoad() {
  if (!CR.base) return renderCraft();
  CR.busy = true; renderCraft();
  try { CR.data = await call(api("craft/mods"), { base: CR.base, ilvl: CR.ilvl }); } catch (e) { CR.data = { error: e.message }; }
  // Keep only modifiers that still exist at this item level
  const ids = new Set((CR.data.groups || []).flatMap((g) => g.tiers.filter((x) => x.level <= CR.ilvl).map((x) => x.id)));
  CR.mods = CR.mods.filter((id) => ids.has(id));
  const lim = CR.data.socketLimit || 0;
  if (CR.sockets == null || CR.sockets > lim) CR.sockets = lim;
  CR.runes = CR.runes.slice(0, CR.sockets);
  craftEval();
}
async function craftEval() {
  if (!CR.data || CR.data.error) { CR.busy = false; return renderCraft(); }
  const seq = ++CR.seq;
  CR.busy = true; renderCraft(); setBusy("Calculating the crafted item", true);
  try {
    const r = await call(api("craft/evaluate"), { base: CR.base, ilvl: CR.ilvl, mods: CR.mods, roll: CR.roll, rank: true, slot: CR.socket, sockets: CR.sockets || 0, runes: CR.runes });
    if (seq === CR.seq) CR.ev = r;
  } catch (e) { if (seq === CR.seq) CR.ev = { error: e.message }; }
  setBusy("Calculating the crafted item", false);
  if (seq === CR.seq) { CR.busy = false; renderCraft(); }
}
function craftTier(id) {
  for (const g of CR.data?.groups || []) { const x = g.tiers.find((y) => y.id === id); if (x) return { g, x }; }
  return null;
}
function craftGain(r) {
  if (!r) return null;
  if (CR.sort === "DPS") return r.dpsPercent;
  if (CR.sort === "TotalEHP") return r.ehpPercent;
  const v = r.delta[CR.sort] ?? 0;
  return LOWER_IS_BETTER.has(CR.sort) ? -v : v;
}
function craftGainText(v) {
  if (v == null) return "";
  return CR.sort === "DPS" || CR.sort === "TotalEHP" || CR.sort === "MovementSpeed" ? pct(v) : (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), Math.abs(v) < 10 ? 1 : 0);
}

function renderCraft() {
  const el = $("view-craft");
  if (!CR.bases) { el.innerHTML = `<div class="msg">${t("Loading…")}</div>`; return; }
  if (CR.error) { el.innerHTML = `<div class="msg err">${esc(CR.error)}</div>`; return; }
  const types = [...new Set(CR.bases.map((b) => b.type))].sort((a, b) => t(a).localeCompare(t(b)));
  const bases = CR.bases.filter((b) => b.type === CR.type);
  const d = CR.data, ev = CR.ev && !CR.ev.error ? CR.ev : null;
  const used = new Set(CR.mods.map((id) => craftTier(id)?.g.key));
  const count = (type) => CR.mods.filter((id) => craftTier(id)?.g.type === type).length;
  const limit = d?.limit || 3;
  const isJewel = CR.type === "Jewel";
  const own = CRAFT_OWN[CR.type] || [];
  const sorts = [...own, ...CRAFT_SORTS];
  if (!sorts.some(([k]) => k === CR.sort)) CR.sort = "DPS";
  const socketName = (so) => t("Socket near {n}", { n: so.near || so.slot }) + (so.points ? " · " + t("{n} points for the path", { n: so.points }) : "") + (so.worn ? " · " + so.worn : "");
  const rank = new Map((ev?.ranking || []).map((r) => [r.key, r]));

  // Chosen modifiers, 3 prefixes and 3 suffixes, each with its tier
  const slotRows = (type) => {
    const ids = CR.mods.filter((id) => craftTier(id)?.g.type === type);
    let h = "";
    for (let i = 0; i < limit; i++) {
      const id = ids[i];
      if (!id) { h += `<div class="cm empty">${t("Free {type}", { type: t(type) })}</div>`; continue; }
      const { g, x } = craftTier(id);
      const tiers = g.tiers.filter((y) => y.level <= CR.ilvl);
      h += `<div class="cm"><div class="ml">${x.lines.map(esc).join("<br>")}<span class="src ${g.source}">${t(g.source)}</span>${x.essences ? `<span class="ess">${esc(t("Essence: {list}", { list: x.essences.join(", ") }))}</span>` : ""}</div>` +
        `<select data-tier="${esc(id)}" aria-label="${t("Tier")}">${tiers.map((y) => `<option value="${esc(y.id)}" ${y.id === id ? "selected" : ""}>T${y.tier} · ${t("Lv")} ${y.level}</option>`).join("")}</select>` +
        `<button class="btn icon small" data-del="${esc(id)}" aria-label="${t("Remove")}" title="${t("Remove")}">×</button></div>`;
    }
    return h;
  };

  // Sockets: how many, and a rune or soul core in each (sorted by the chosen value, with its gain)
  function socketRows() {
    const lim = d?.socketLimit || 0;
    if (!lim) return "";
    let h = `<div class="cm-head">${t("Sockets")}</div><div class="cm sock"><div class="ml">${t("Number of sockets")}</div>` +
      `<select id="crSockets" aria-label="${t("Number of sockets")}">${Array.from({ length: lim + 1 }, (_, i) => `<option value="${i}" ${i === CR.sockets ? "selected" : ""}>${i}</option>`).join("")}</select></div>`;
    const opts = ev?.runeOptions || [];
    const rr = new Map((ev?.runeRanking || []).map((r) => [r.name, r]));
    const sorted = [...opts].sort((a, b) => (craftGain(rr.get(b.name)) ?? -1e9) - (craftGain(rr.get(a.name)) ?? -1e9) || a.name.localeCompare(b.name));
    for (let i = 0; i < (CR.sockets || 0); i++) {
      const cur = CR.runes[i] || "None";
      const curOpt = opts.find((o) => o.name === cur);
      h += `<div class="cm sock"><div class="ml">${t("Socket {n}", { n: i + 1 })}${curOpt ? `<span class="d">${curOpt.lines.map(esc).join(", ")}</span>` : ""}</div>` +
        `<select data-rune="${i}" aria-label="${t("Socket {n}", { n: i + 1 })}"><option value="None">${t("Empty")}</option>` +
        sorted.map((o) => {
          const g = craftGain(rr.get(o.name));
          return `<option value="${esc(o.name)}" ${o.name === cur ? "selected" : ""}>${esc(o.name)}${g ? " (" + craftGainText(g) + ")" : ""}</option>`;
        }).join("") + `</select></div>`;
    }
    return h;
  }

  // Omens: the ones that fit the item now, and all crafting omens to look up (not for magic flasks and charms)
  function omenPanel() {
    if (!d || d.error || limit < 2) return "";
    const hasDes = CR.mods.some((id) => craftTier(id)?.g.source === "desecrated");
    const hints = omenHints(count("Prefix"), count("Suffix"), limit, hasDes);
    const row = (o, why) => `<div class="omen"><div class="n">${esc(o.name)}<span class="cur">${esc(o.currency)}</span></div><div class="d">${esc(omenText(o))}</div>${why ? `<div class="why">${esc(why)}</div>` : ""}</div>`;
    const byCur = [...new Set(OMENS.map((o) => o.currency))];
    return `<section class="panel c-omen"><h2>${t("Omens")}<span class="sub">${t("Fit your item now")}</span></h2>` +
      (hints.length ? hints.map((h) => row(h.o, h.why)).join("") : `<div class="note">${t("No omen fits this item right now.")}</div>`) +
      `<details class="omen-all"><summary>${t("All crafting omens")}</summary>` +
      byCur.map((c) => `<div class="cm-head">${esc(c)}</div>` + OMENS.filter((o) => o.currency === c).map((o) => row(o)).join("")).join("") +
      `<div class="note">${t("Effects from poe2db.tw. Omens change only which modifiers a currency can hit, not the chances of each modifier; PoB has no roll weights.")}</div></details></section>`;
  }

  // Comparison with the worn item
  let cmp = "";
  if (ev) {
    const a = ev.equipped, b = ev.crafted || {};
    const row = (label, k, dd = 0, isPct = false) => {
      const diff = (b[k] ?? 0) - (a[k] ?? 0);
      return `<tr><td>${t(label)}</td><td class="v">${fmt(a[k], dd)}${isPct ? " %" : ""}</td><td class="v">${fmt(b[k], dd)}${isPct ? " %" : ""}</td><td class="v ${sign(Math.round((LOWER_IS_BETTER.has(k) ? -diff : diff) * 10))}">${Math.abs(diff) < 0.05 ? "" : (diff > 0 ? "+" : "−") + fmt(Math.abs(diff), dd)}</td></tr>`;
    };
    const dps = a.DPS ? (b.DPS / a.DPS - 1) * 100 : 0;
    const req = ev.requirements || {};
    const missing = ["str", "dex", "int"].filter((k) => (req[k] || 0) > (S.ov?.stats?.[k[0].toUpperCase() + k.slice(1)] ?? 999));
    const where = isJewel ? (ev.sockets || []).find((so) => so.slot === ev.slot) : null;
    cmp = `<div class="facts"><div class="fact"><span class="dot ${dps >= 0 ? "ok" : "warn"}"></span>${esc(isJewel
        ? t("{skill}: {pct} with this jewel in the socket", { skill: ev.mainSkill || "DPS", pct: pct(dps) })
        : t("{skill}: {pct} compared with your {slot}", { skill: ev.mainSkill || "DPS", pct: pct(dps), slot: t(ev.slot) }))}</div>` +
      (ev.forcedActive ? `<div class="fact"><span class="dot ok"></span>${esc(t("Calculated with the {item} in use.", { item: t(CR.type === "Flask" ? "flask" : "charm") }))}</div>` : "") +
      (ev.pathPoints ? `<div class="fact"><span class="dot warn"></span>${esc(t("Includes the {n} passive points on the path to the socket.", { n: ev.pathPoints }))}</div>` : "") +
      (missing.length ? `<div class="fact"><span class="dot warn"></span>${t("Attribute requirements not met: {list}", { list: missing.map((k) => `${k.toUpperCase()} ${req[k]}`).join(", ") })}</div>` : "") +
      (ev.unsupportedLines?.length ? `<div class="fact"><span class="dot warn"></span>${esc(t("Not calculated by PoB: {list}", { list: ev.unsupportedLines.join("; ") }))}</div>` : "") + `</div>` +
      `<table class="t" style="margin-top:10px"><tr><th></th><th class="v">${t(isJewel ? "Now" : "Worn")}</th><th class="v">${t("Crafted")}</th><th class="v">${t("Change")}</th></tr>` +
      own.filter(([k]) => a[k] != null || b[k] != null).map(([k, l]) => row(l, k, k.endsWith("Duration") ? 1 : 0, k === "InstantPercent" || k === "ItemEffect")).join("") +
      row("Main skill DPS", "DPS") + row("EHP", "TotalEHP") + row("Life", "Life") + row("Energy shield", "EnergyShield") + row("Mana", "Mana") +
      row("Fire", "FireResist", 0, true) + row("Cold", "ColdResist", 0, true) + row("Lightning", "LightningResist", 0, true) + row("Chaos", "ChaosResist", 0, true) +
      row("Evasion", "Evasion") + row("Armour", "Armour") + row("Spirit", "Spirit") + `</table>` +
      (isJewel && where && !where.worn ? "" : `<div class="note">${esc(t("Replaces: {item}", { item: typeof ev.replaces === "string" ? t("(empty)") : ev.replaces.name }))}</div>`);
  } else if (CR.ev?.error) cmp = `<div class="msg err">${esc(CR.ev.error)}</div>`;

  // Essences that give a modifier of this group (the best tier an essence gives, with its essence)
  const essOf = (g) => {
    const x = g.tiers.find((y) => y.essences);
    return x ? t("Essence: {list}", { list: x.essences.slice(-1)[0] + (x.tier > 1 ? ` (T${x.tier})` : "") }) : "";
  };

  // Modifier list with each modifier's gain (best tier at this item level, added to the item so far)
  let list = "";
  if (d && !d.error) {
    const q = CR.q.trim().toLowerCase();
    const groups = d.groups.filter((g) => g.best && (CR.src === "all" || g.source === CR.src || (CR.src === "essence" && g.tiers.some((y) => y.essences))) &&
      (!q || g.tiers.some((x) => x.lines.join(" ").toLowerCase().includes(q))));
    groups.sort((a, b) => (craftGain(rank.get(b.key)) ?? -1e9) - (craftGain(rank.get(a.key)) ?? -1e9) || a.label.localeCompare(b.label));
    list = groups.map((g) => {
      const x = g.tiers.find((y) => y.id === g.best);
      const fits = !used.has(g.key) && count(g.type) < limit;
      const gain = craftGain(rank.get(g.key));
      return `<button class="mod-row ${fits ? "" : "off"}" data-add="${esc(g.best)}" ${fits ? "" : "disabled"}>` +
        `<span class="ml">${x.lines.map(esc).join("<br>")}</span>` +
        `<span class="meta">${t(g.type)} · <span class="src ${g.source}">${t(g.source)}</span> · T${x.tier}/${g.tiers.length} · ${t("Lv")} ${x.level}` +
          (essOf(g) ? ` · <span class="ess">${esc(essOf(g))}</span>` : "") + `</span>` +
        `<span class="gain ${gain > 0 ? "pos" : gain < 0 ? "neg" : "muted"}">${fits && gain ? craftGainText(gain) : ""}</span></button>`;
    }).join("") || `<div class="msg">${t("No modifiers found.")}</div>`;
  } else if (d?.error) list = `<div class="msg err">${esc(d.error)}</div>`;

  el.innerHTML = `<div class="page-head"><h1>${t("Crafting")}</h1><span class="sub">${t("Build an item from PoB's modifier data. Gains are calculated with Path of Building.")}</span></div>` +
    `<div class="craft"><div class="c-left">` +
    `<section class="panel c-base"><h2>${t("Base")}</h2><div class="form">` +
      `<label>${t("Item class")}<select id="crType">${types.map((x) => `<option value="${esc(x)}" ${x === CR.type ? "selected" : ""}>${esc(t(x))}</option>`).join("")}</select></label>` +
      `<label>${t("Base type")}<select id="crBase">${bases.map((b) => `<option value="${esc(b.name)}" ${b.name === CR.base ? "selected" : ""}>${esc(b.name)} · ${t("Lv")} ${b.level}</option>`).join("")}</select></label>` +
      `<div class="line"><label>${t("Item level")}<input type="number" id="crIlvl" min="1" max="100" value="${CR.ilvl}" style="width:90px"></label>` +
      `<label>${t("Rolls")}<select id="crRoll"><option value="1" ${CR.roll === 1 ? "selected" : ""}>${t("Highest")}</option><option value="0.5" ${CR.roll === 0.5 ? "selected" : ""}>${t("Middle")}</option><option value="0" ${CR.roll === 0 ? "selected" : ""}>${t("Lowest")}</option></select></label></div>` +
      (ev?.choices ? `<label>${t("Slot")}<select id="crSocket">${ev.choices.map((ch) => `<option value="${esc(ch.slot)}" ${ch.slot === ev.slot ? "selected" : ""}>${esc(t(ch.slot))}${ch.worn ? " · " + esc(ch.worn) : " · " + t("(empty)")}</option>`).join("")}</select></label>` : "") +
      (isJewel && ev?.sockets ? `<label>${t("Socket")}<select id="crSocket">${ev.sockets.map((so) => `<option value="${esc(so.slot)}" ${so.slot === ev.slot ? "selected" : ""}>${esc(socketName(so))}</option>`).join("")}</select></label>` : "") +
      (d?.implicit ? `<div class="note">${t("Implicit")}: ${esc(d.implicit)}</div>` : "") +
    `</div></section>` +
    `<section class="panel c-item"><h2>${t("Your item")}<span class="sub">${CR.busy ? `<span class="dot busy"></span>` : ""}${count("Prefix")}/${limit} ${t("Prefix")} · ${count("Suffix")}/${limit} ${t("Suffix")}</span></h2>` +
      `<div class="cm-head">${t("Prefixes")}</div>${slotRows("Prefix")}<div class="cm-head">${t("Suffixes")}</div>${slotRows("Suffix")}` + socketRows() +
      `<div class="line" style="margin-top:10px"><button class="btn small" id="crCopy" ${ev ? "" : "disabled"}>${t("Copy item text")}</button>` +
      `<button class="btn small ghost" id="crClear" ${CR.mods.length ? "" : "disabled"}>${t("Clear")}</button></div>${cmp}</section>` + omenPanel() + `</div>` +
    `<section class="panel c-mods"><h2>${t("Modifiers")}<span class="sub">${t("Gain of the best tier at this item level")}</span></h2>` +
      `<div class="line mod-filter"><input type="text" id="crQ" placeholder="${t("Search")}" value="${esc(CR.q)}">` +
      `<select id="crSrc" aria-label="${t("Source")}">${["all", "natural", "essence", "desecrated"].map((x) => `<option value="${x}" ${x === CR.src ? "selected" : ""}>${t(x === "all" ? "All sources" : x)}</option>`).join("")}</select>` +
      `<select id="crSort" aria-label="${t("Sort by")}">${sorts.map(([k, l]) => `<option value="${k}" ${k === CR.sort ? "selected" : ""}>${t("Sort: {by}", { by: t(l) })}</option>`).join("")}</select></div>` +
      `<div class="mod-list">${list}</div></section></div>`;

  $("crType").onchange = (e) => { CR.type = e.target.value; CR.socket = "auto"; CR.sockets = null; CR.runes = []; pickCraftBase(); };
  if ($("crSocket")) $("crSocket").onchange = (e) => { CR.socket = e.target.value; craftEval(); };
  $("crBase").onchange = (e) => { CR.base = e.target.value; CR.mods = []; CR.ev = null; CR.sockets = null; CR.runes = []; craftLoad(); };
  if ($("crSockets")) $("crSockets").onchange = (e) => { CR.sockets = Number(e.target.value); CR.runes = CR.runes.slice(0, CR.sockets); craftEval(); };
  el.querySelectorAll("[data-rune]").forEach((s) => (s.onchange = () => {
    const i = Number(s.dataset.rune);
    while (CR.runes.length < i) CR.runes.push("None");
    CR.runes[i] = s.value; craftEval();
  }));
  $("crIlvl").onchange = (e) => { CR.ilvl = Math.max(1, Math.min(100, Number(e.target.value) || 82)); craftLoad(); };
  $("crRoll").onchange = (e) => { CR.roll = Number(e.target.value); craftEval(); };
  $("crSrc").onchange = (e) => { CR.src = e.target.value; renderCraft(); };
  $("crSort").onchange = (e) => { CR.sort = e.target.value; renderCraft(); };
  $("crQ").oninput = (e) => { CR.q = e.target.value; const p = e.target.selectionStart; renderCraft(); const n = $("crQ"); n.focus(); n.setSelectionRange(p, p); };
  $("crClear").onclick = () => { CR.mods = []; craftEval(); };
  $("crCopy").onclick = async () => { try { await navigator.clipboard.writeText(CR.ev.text); showNotice(t("Item text copied")); } catch {} };
  el.querySelectorAll("[data-add]").forEach((b) => (b.onclick = () => { CR.mods.push(b.dataset.add); craftEval(); }));
  el.querySelectorAll("[data-del]").forEach((b) => (b.onclick = () => { CR.mods = CR.mods.filter((x) => x !== b.dataset.del); craftEval(); }));
  el.querySelectorAll("[data-tier]").forEach((s) => (s.onchange = () => { CR.mods = CR.mods.map((x) => (x === s.dataset.tier ? s.value : x)); craftEval(); }));
}

/* ---------- Chat ---------- */
function scrollChat() { const l = $("chatLog"); requestAnimationFrame(() => (l.scrollTop = l.scrollHeight)); }
function chatMsg(role, text, steps) {
  const l = $("chatLog");
  l.querySelector(".hint")?.remove();
  const d = document.createElement("div");
  d.className = `m ${role}`; d.textContent = text; l.appendChild(d);
  if (steps?.length) { const s = document.createElement("div"); s.className = "steps"; s.textContent = steps.join("  "); l.appendChild(s); }
  scrollChat();
  return d;
}
function chatHint() {
  $("chatLog").innerHTML = `<div class="hint">${t("Ask about your build, paste an item from the game, or start with:")}<br>` +
    ["Where should I put my next 3 passive points?", "Which support gems should I change?", "What are my weak spots?", "Show my upgrade plan."]
      .map((q) => `<button class="btn small">${esc(t(q))}</button>`).join("") + `</div>`;
  $("chatLog").querySelectorAll(".hint button").forEach((b) => (b.onclick = () => { $("chatText").value = b.textContent; sendChat(); }));
}
async function loadChat() {
  try {
    const r = await call(api("chat"));
    $("chatLog").innerHTML = "";
    if (!r.messages.length) chatHint();
    r.messages.forEach((m) => chatMsg(m.role, m.content));
  } catch { chatHint(); }
}
// Readable progress line from a server log line such as "(PoB: compare_item {...})"
function stepText(line) {
  const m = /^\(PoB: (\w+)/.exec(line || "");
  if (m) return t("Calculating in PoB: {tool}", { tool: t(TOOL_NAMES[m[1]] || m[1]) });
  if (/item \d+ detected/.test(line || "")) return t("Item detected");
  return "";
}
const TOOL_NAMES = {
  build_overview: "build overview", compare_item: "item comparison", suggest_passives: "passive suggestions", anoint_options: "anoints",
  evaluate_passive: "passive node", gem_options: "support gems", find_weak_spots: "weak spots",
  show_plan: "upgrade plan", add_plan_entry: "plan entry", update_plan_entry: "plan entry", remove_plan_entry: "plan entry",
};

async function sendChat() {
  const input = $("chatText"), text = input.value.trim();
  if (!text || S.chatBusy) return;
  S.chatBusy = true; $("chatSend").disabled = true; input.value = "";
  chatMsg("user", text);
  // Visible "thinking" bubble: animated dots, elapsed seconds and the step the assistant is on
  const wait = document.createElement("div");
  wait.className = "m assistant thinking"; wait.setAttribute("role", "status");
  wait.innerHTML = `<span class="dots" aria-hidden="true"><i></i><i></i><i></i></span><span class="tl"></span>`;
  $("chatLog").appendChild(wait); scrollChat();
  const started = Date.now();
  const label = (step) => {
    wait.querySelector(".tl").textContent = `${step || t("Thinking…")} · ${fmt((Date.now() - started) / 1000, 0)} s`;
  };
  let step = ""; label(step);
  // Live view: the answer text appears in its own bubble above the progress line while it is written
  let live = null, polling = false;
  const tick = setInterval(async () => {
    if (polling) return;
    polling = true;
    try {
      const st = await call(api("chat/status"));
      const s = stepText((st.steps || []).slice(-1)[0]);
      if (s) step = s;
      if (st.partial) {
        if (!live) { live = document.createElement("div"); live.className = "m assistant live"; $("chatLog").insertBefore(live, wait); }
        if (live.textContent !== st.partial) { live.textContent = st.partial; step = t("Writing…"); scrollChat(); }
      } else if (live) { live.remove(); live = null; }
    } catch {}
    polling = false;
    label(step);
  }, 300);
  setBusy("The assistant is answering", true);
  try {
    const r = await call(api("chat"), { message: text });
    clearInterval(tick); live?.remove();
    wait.remove(); chatMsg("assistant", r.answer, [...(r.steps || []), `${fmt(r.seconds, 0)} s`]);
    if (r.steps?.some((s) => /plan_entry/.test(s))) loadPlan();
  } catch (e) { wait.className = "m assistant err"; wait.textContent = e.message; }
  clearInterval(tick);
  S.chatBusy = false; $("chatSend").disabled = false; setBusy("The assistant is answering", false);
}
$("chatForm").onsubmit = (e) => { e.preventDefault(); sendChat(); };
$("chatText").addEventListener("keydown", (e) => {
  // Enter sends; Shift+Enter is a new line. Pasted item texts keep their line breaks.
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); sendChat(); }
});
$("chatReset").onclick = async () => { try { await call(api("chat/reset"), {}); } catch {} chatHint(); };

/* ---------- Tree: drawn like PoB's window, with PoB's own graphics ---------- */
const cv = $("treeCv"), cx = cv.getContext("2d");
let byId = new Map(), sheets = {}, tview = null, drawQueued = false;
// true once the user moved or zoomed the tree; then a refresh keeps their view, otherwise the tree stays
// centred on the allocated passives (e.g. an OBS source nobody touches)
let userView = false;

async function loadTree() {
  if (!S.char || S.tree) return;
  setBusy("Loading the passive tree", true);
  try {
    S.tree = await call(api("tree"));
    byId = new Map(S.tree.nodes.map((n) => [n.id, n]));
    sheets = {}; tview = null;
    for (const f of new Set(Object.values(S.tree.sprites).map((s) => s[0]))) {
      const img = new Image(); img.onload = queueDraw; img.src = `/treeimg/${S.tree.version}/${f}`; sheets[f] = img;
    }
  } catch (e) { S.tree = { error: e.message }; }
  setBusy("Loading the passive tree", false);
  loadPassives(); loadHeat();
  queueDraw(); renderInspector();
}
async function loadPassives() {
  if (!S.char || S.focus === "none") { renderInspector(); queueDraw(); return; }
  const key = `${S.char}|${S.pts}`;
  if (S.ps?.key === key) { renderInspector(); queueDraw(); return; }
  S.ps = { key, busy: true }; renderInspector();
  setBusy("Rating reachable passives", true);
  try { S.ps = { key, ...(await call(api("passives") + "?max_points=" + S.pts)) }; }
  catch (e) { S.ps = { key, error: e.message }; }
  setBusy("Rating reachable passives", false);
  if (!userView) tview = null;   // the home view includes the suggested paths: fit it again now that they are known
  renderInspector(); queueDraw();
  loadExtras();
}
// Jewel sockets and anoints: the same for every number of points, so they load once per build
async function loadExtras() {
  if (S.extras) return;
  const mine = S.extras = { sockets: { busy: true }, anoints: { busy: true } };
  for (const k of ["sockets", "anoints"]) {
    try { mine[k] = await call(api(k)); } catch (e) { mine[k] = { error: e.message }; }
    if (S.extras !== mine) return;   // another character or build meanwhile
    if (S.view === "tree") renderInspector();
  }
}
// Passives PoB rates with 0: their gain holds for one Ambush hit only, so they never share a list with DPS values
function ambushHtml(r, rowOf) {
  const a = r?.ambush; if (S.focus !== "damage" || !a || !(a.rated?.length || a.textOnly?.length)) return "";
  return `<h3>${t("For Ambush and Darkness")}</h3>` + (a.rated || []).slice(0, 5).map((n) => rowOf(n, pct(n.ambushPercent),
      (n.onlyHighAlert ? `<div class="cond">${t("Only against an enemy on High Alert.")}</div>` : "") + (n.notRated ? `<div class="cond">${esc(t("Not in the number: {lines}", { lines: n.notRated.join("; ") }))}</div>` : ""))).join("") +
    (a.textOnly || []).slice(0, 4).map((n) => rowOf(n, "?", `<div>${esc(n.stats.join("; "))}</div>`)).join("") +
    `<div class="note">${esc(t("Own estimate for one Ambush hit of {skill} with full Darkness ({n}), not Path of Building's DPS. Do not compare it with the lists above. ? = no number possible.", { skill: r.mainSkill, n: a.now.darkness }))}</div>`;
}
function extrasHtml() {
  const x = S.extras; if (!x || S.focus === "none") return "";
  const def = S.focus === "defence", busy = `<div class="busy-line"><span class="dot busy"></span>${t("Calculating…")}</div>`;
  const list = (r, rows) => r.busy ? busy : r.error ? `<div class="err">${esc(r.error)}</div>` : rows();
  const row = (id, name, gain, detail) => `<div class="sug" data-node="${id}" tabindex="0"><span class="i">◆</span><span class="n">${esc(name)}</span><span class="g">${pct(gain)}</span><span class="d">${detail}</span></div>`;
  const gainRow = (id, name, gain, detail) => row(id, name, 0, detail).replace(/<span class="g">.*?<\/span>/, `<span class="g">${gain}</span>`);
  const points = (n) => n === 1 ? t("{n} point", { n: 1 }) : t("{n} points ", { n }).trim();
  const key = def ? "defence" : "damage", j = x.sockets[key + "Jewel"];
  return ambushHtml(S.ps, (n, gain, more) => gainRow(n.id, n.name, gain, points(n.points) + (n.via?.length ? esc(t(" · via {list}", { list: n.via.join(", ") })) : "") + more)) + `<h3>${t("Free jewel sockets")}</h3>` + list(x.sockets, () => !(x.sockets.sockets || []).length || !j ? `<div class="empty">${t("None within 4 points.")}</div>`
    : x.sockets.sockets.slice(0, 3).filter((s) => s[key]).map((s) => row(s.id, t("near {name}", { name: s.near }), def ? s[key].ehpPercent : s[key].dpsPercent,
        s.allocated ? t("allocated and empty") : s.points === 1 ? t("{n} point", { n: 1 }) : t("{n} points ", { n: s.points }).trim())).join("") +
      `<div class="note">${esc(t("With this rare jewel (three best modifiers, average rolls): {jewel}", { jewel: `${j.base}: ${j.lines.join(", ")}` }))}</div>`) +
    `<h3>${t("Anoint on the amulet")}</h3>` + list(x.anoints, () => (x.anoints.wornName ? `<div class="sub">${esc(t("Worn: {name}", { name: x.anoints.wornName }) +
        (x.anoints.worn ? ` (${pct(def ? x.anoints.worn.ehpPercent : x.anoints.worn.dpsPercent)})` : ""))}</div>` : "") +
      ((def ? x.anoints.bestForDefence : x.anoints.bestForDamage) || []).slice(0, 5).map((a) => row(a.id, a.name, def ? a.ehpPercent : a.dpsPercent,
        `${def ? "DPS" : "EHP"} ${pct(def ? a.dpsPercent : a.ehpPercent)} · ${esc(a.emotions.join(", "))}${condNotes(a)}`)).join("") +
      `<div class="note">${t("Compared with the amulet without an anoint. Notables for Ambush, Darkness, Shades or Stealth are missing here: PoB does not calculate them, or only with the setting “Are you in Stealth?” on.")}</div>`) +
    (x.anoints.ambush ? ambushHtml(x.anoints, (n, gain, more) => gainRow(n.id, n.name, gain, esc((n.emotions || []).join(", ")) + more)).replace(t("For Ambush and Darkness"), t("Anoints for Ambush and Darkness")) : "");
}
// Conditions PoB counts as always met (or never) for a passive; from passives.lua
function condText(c) {
  if (c.kind === "critPart") return t(c.inPacks === "never"
    ? "Counted as active {p} % of the time ({crit} % crit chance at {hits} hits per second against a single target). In packs you crit much sooner, so it is almost never active there."
    : "Counted as active {p} % of the time ({crit} % crit chance at {hits} hits per second against a single target). In packs you crit much sooner, so it is almost always active there.",
    { p: c.activePercent, crit: c.critChance, hits: fmt(c.hitsPerSecond, 2) });
  return t({ critNever: "Counted as never active: you crit too often for it.", critAlways: "Counted as always active: you crit regularly.",
    fullLife: "Only on Full Life. Counted because the configuration says you always are.",
    manaShort: "Takes damage from mana, but the main skill already lacks {n} mana per second, so the mana pool is rarely full in a fight.",
    rareUnique: "Only against rare and unique enemies.",
    notHit: "Only while you have not been hit in the last 4 seconds. Path of Building counts it as always active." }[c.kind] || c.kind, { n: fmt(c.manaMissingPerSecond, 1) });
}
const condNotes = (x) => (x.conditions || []).map((c) => `<div class="cond">${esc(condText(c))}</div>`).join("");
function sugList() {
  if (!S.ps || S.ps.busy || S.ps.error || S.focus === "none") return [];
  return (S.focus === "defence" ? S.ps.bestForDefence : S.ps.bestForDamage) || [];
}
function planSets() {
  const ids = new Set(), targets = new Map();
  sugList().forEach((s, i) => {
    if (S.sug != null && S.sug !== i) return;      // one suggestion picked: show only its path
    (s.ids || []).forEach((id) => ids.add(id)); targets.set(s.id, i + 1);
  });
  return { ids, targets };
}
function sprite(name, x, y, hw, hh = hw) {
  const s = name && S.tree.sprites[name]; if (!s) return false;
  const img = sheets[s[0]]; if (!img || !img.complete || !img.naturalWidth) return false;
  cx.drawImage(img, s[1], s[2], s[3], s[4], x - hw, y - hh, hw * 2, hh * 2);
  return true;
}
function sizeCanvas() {
  const r = cv.getBoundingClientRect(), dpr = window.devicePixelRatio || 1;
  const w = Math.max(1, Math.round(r.width * dpr)), h = Math.max(1, Math.round(r.height * dpr));
  if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
  return r;
}
// Fits nodes into the part of the canvas that floating surfaces do not cover (the #treeSafe probe),
// and returns the view for the whole canvas, which runs underneath those surfaces.
function fitView(nodes, minPad = 300) {
  const box = sizeCanvas();
  const sr = $("treeSafe").getBoundingClientRect();
  const safe = sr.width > 50 && sr.height > 50
    ? { l: sr.left - box.left, t: sr.top - box.top, w: sr.width, h: sr.height }
    : { l: 0, t: 0, w: box.width || 16, h: box.height || 9 };
  const ar = safe.w / safe.h;
  let x0 = Math.min(...nodes.map((n) => n.x)), x1 = Math.max(...nodes.map((n) => n.x));
  let y0 = Math.min(...nodes.map((n) => n.y)), y1 = Math.max(...nodes.map((n) => n.y));
  const pad = Math.max(x1 - x0, y1 - y0) * 0.08 + minPad;
  x0 -= pad; x1 += pad; y0 -= pad; y1 += pad;
  let w = x1 - x0, h = y1 - y0;
  if (w / h < ar) { const nw = h * ar; x0 -= (nw - w) / 2; w = nw; } else { const nh = w / ar; y0 -= (nh - h) / 2; h = nh; }
  const u = w / safe.w;                       // tree units per CSS pixel
  return { x: x0 - safe.l * u, y: y0 - safe.t * u, w: (box.width || safe.w) * u, h: (box.height || safe.h) * u };
}
function homeView() {
  const plan = planSets().ids;
  const mine = S.tree.nodes.filter((n) => !n.asc && (n.a || plan.has(n.id)));
  return fitView(mine.length ? mine : S.tree.nodes.filter((n) => !n.asc));
}
function queueDraw() { if (!drawQueued) { drawQueued = true; requestAnimationFrame(() => { drawQueued = false; drawTree(); }); } }
function drawTree() {
  if (S.view !== "tree" || !S.tree || S.tree.error) return;
  const box = sizeCanvas(); if (!box.width) return;
  if (!tview) tview = homeView();
  if (S.focusNode != null) {            // "Show in tree" from another view
    const fn = byId.get(S.focusNode); S.focusNode = null;
    if (fn) { userView = true; tview = fitView([fn], 1400); renderInspector(); }
  }
  tview.h = tview.w * box.height / box.width;
  const dpr = cv.width / box.width, s = cv.width / tview.w;
  cx.setTransform(1, 0, 0, 1, 0, 0);
  cx.fillStyle = "#07070a"; cx.fillRect(0, 0, cv.width, cv.height);
  cx.setTransform(s, 0, 0, s, -tview.x * s, -tview.y * s);
  const px = (1 / s) * dpr;                    // tree units per CSS pixel
  const { ids: plan, targets } = planSets();
  const m = 600, inV = (x, y) => x > tview.x - m && x < tview.x + tview.w + m && y > tview.y - m && y < tview.y + tview.h + m;
  const T = S.tree;

  cx.globalAlpha = 0.9;
  for (const b of T.bgs) sprite(b.img, b.x, b.y, b.w, b.h);
  cx.globalAlpha = 1;

  const path = (a, b, e) => {
    cx.moveTo(a.x, a.y);
    if (e.r) {
      const a1 = Math.atan2(a.y - e.cy, a.x - e.cx), a2 = Math.atan2(b.y - e.cy, b.x - e.cx);
      let d = a2 - a1; while (d > Math.PI) d -= 2 * Math.PI; while (d < -Math.PI) d += 2 * Math.PI;
      cx.arc(e.cx, e.cy, e.r, a1, a1 + d, d < 0);
    } else cx.lineTo(b.x, b.y);
  };
  const groups = { n: [], p: [], a: [] };
  for (const e of T.edges) {
    const a = byId.get(e.a), b = byId.get(e.b);
    if (!a || !b || (!inV(a.x, a.y) && !inV(b.x, b.y))) continue;
    groups[a.a && b.a ? "a" : (a.a || plan.has(a.id)) && (b.a || plan.has(b.id)) && (plan.has(a.id) || plan.has(b.id)) ? "p" : "n"].push([a, b, e]);
  }
  const stroke = (list, style, width, dash) => {
    if (!list.length) return;
    cx.beginPath(); for (const [a, b, e] of list) path(a, b, e);
    cx.strokeStyle = style; cx.lineWidth = width; cx.setLineDash(dash || []); cx.stroke();
  };
  stroke(groups.n, "rgba(118, 104, 82, .55)", Math.max(7, 1.2 * px));
  stroke(groups.a, "rgba(232, 196, 106, .35)", Math.max(22, 4.5 * px));
  stroke(groups.a, "#e8c46a", Math.max(9, 2 * px));
  stroke(groups.p, "#49c26b", Math.max(9, 2 * px), [Math.max(24, 6 * px), Math.max(18, 4 * px)]);
  cx.setLineDash([]);

  const tiny = (2 * 37 * s) / dpr < 5;          // far out: dots instead of graphics
  const heat = S.heat && S.heatData?.power ? new Map(S.heatData.power.map((e) => [e.id, S.focus === "defence" ? e.e : e.d]).filter(([, v]) => v > 0)) : null;
  const heatMax = heat && heat.size ? Math.max(...heat.values()) : 1;
  for (const n of T.nodes) {
    if (!inV(n.x, n.y)) continue;
    const st = n.a ? "a" : plan.has(n.id) ? "p" : "u";
    if (tiny) {
      cx.fillStyle = st === "a" ? "#e8c46a" : st === "p" ? "#49c26b" : "#5b5244";
      cx.beginPath(); cx.arc(n.x, n.y, (n.t === "n" ? 1.6 : 2.6) * px, 0, 7); cx.fill();
    } else {
      if (n.ic && n.tw) { cx.globalAlpha = st === "a" ? 1 : 0.45; sprite(n.ic, n.x, n.y, n.tw); cx.globalAlpha = 1; }
      const fr = st === "a" ? n.fa : st === "p" ? n.fp : n.fu;
      if (!sprite(fr, n.x, n.y, n.ow || n.tw || 30) && n.t !== "c") {
        cx.strokeStyle = st === "a" ? "#e8c46a" : "#6b604c"; cx.lineWidth = 4;
        cx.beginPath(); cx.arc(n.x, n.y, (n.ow || 30) * 0.8, 0, 7); cx.stroke();
      }
    }
    if (heat && heat.has(n.id) && st !== "a") {   // heat map: green halo, stronger = more gain per point
      const v = heat.get(n.id) / heatMax;
      cx.fillStyle = `rgba(76, 209, 122, ${0.15 + 0.6 * v})`;
      // at least a few screen pixels, so the colours stay visible when zoomed out
      cx.beginPath(); cx.arc(n.x, n.y, Math.max((n.ow || n.tw || 30) * (0.9 + 0.5 * v), (4 + 7 * v) * px), 0, 7); cx.fill();
    }
    if (st === "p" || S.sel === n.id) {
      cx.strokeStyle = S.sel === n.id ? "#ffb547" : "#49c26b"; cx.lineWidth = Math.max(8, (S.sel === n.id ? 3 : 2) * px);
      cx.beginPath(); cx.arc(n.x, n.y, (n.ow || n.tw || 30) * 1.05 + (tiny ? 6 * px : 0), 0, 7); cx.stroke();
    }
  }

  const showAll = tview.w < 4500;
  cx.textAlign = "center"; cx.lineJoin = "round";
  cx.font = `600 ${12 * px}px "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`;
  // Labels by priority (selected, suggested, allocated, other notables); a label that would
  // overlap one already placed is left out, so names never pile up on each other.
  const cand = [];
  for (const n of T.nodes) {
    if (!n.n || !inV(n.x, n.y) || tview.w > 30000) continue;
    const notable = n.t === "s" || n.t === "k", isT = targets.has(n.id);
    const prio = S.sel === n.id ? 0 : isT ? 1 : notable && (n.a || n.asc) ? 2 : notable && showAll ? 3 : -1;
    if (prio >= 0) cand.push([prio, n, isT]);
  }
  cand.sort((a, b) => a[0] - b[0]);
  const placed = [], lh = 15 * px, gap = 3 * px;
  for (const [, n, isT] of cand) {
    const y = n.y - (n.ow || n.tw || 30) - 4 * px;
    const w = cx.measureText(n.n).width;
    const r = [n.x - w / 2 - gap, y - lh, n.x + w / 2 + gap, y + gap];
    if (placed.some((p) => r[0] < p[2] && r[2] > p[0] && r[1] < p[3] && r[3] > p[1])) continue;
    placed.push(r);
    cx.lineWidth = 3.5 * px; cx.strokeStyle = "rgba(7, 7, 10, .9)"; cx.strokeText(n.n, n.x, y);
    cx.fillStyle = S.sel === n.id ? "#ffb547" : n.a ? "#f3e3b5" : isT ? "#49c26b" : "#a09a8c"; cx.fillText(n.n, n.x, y);
  }
  for (const [id, no] of targets) {
    const n = byId.get(id); if (!n || !inV(n.x, n.y)) continue;
    const r = 9 * px, ox = n.x + (n.ow || 40) * 0.8, oy = n.y + (n.ow || 40) * 0.8;
    cx.fillStyle = "#49c26b"; cx.beginPath(); cx.arc(ox, oy, r, 0, 7); cx.fill();
    cx.fillStyle = "#07070a"; cx.font = `800 ${r * 1.3}px "Segoe UI Variable Display", "Segoe UI", system-ui, sans-serif`;
    cx.fillText(no, ox, oy + r * 0.45);
  }
}
function zoomAt(f, sx, sy) {           // f < 1 zooms in; (sx, sy) is the screen point that stays put
  const box = cv.getBoundingClientRect();
  const w = Math.min(60000, Math.max(800, tview.w * f)); f = w / tview.w;
  const ux = tview.x + ((sx - box.left) / box.width) * tview.w, uy = tview.y + ((sy - box.top) / box.height) * tview.h;
  tview = { x: ux - (ux - tview.x) * f, y: uy - (uy - tview.y) * f, w: tview.w * f, h: tview.h * f };
  queueDraw();
}
(() => {
  const pts = new Map();
  let moved = 0, start = null, last = null;
  const center = () => { const a = [...pts.values()]; return { x: (a[0].x + (a[1] || a[0]).x) / 2, y: (a[0].y + (a[1] || a[0]).y) / 2 }; };
  const dist = () => { const a = [...pts.values()]; return a.length < 2 ? 0 : Math.hypot(a[0].x - a[1].x, a[0].y - a[1].y); };
  cv.addEventListener("pointerdown", (e) => {
    if (!tview) return;
    try { cv.setPointerCapture(e.pointerId); } catch {}
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pts.size === 1) { moved = 0; start = { x: e.clientX, y: e.clientY }; }
    last = { c: center(), d: dist() };
  });
  cv.addEventListener("pointermove", (e) => {
    if (!pts.has(e.pointerId) || !tview) return;
    pts.set(e.pointerId, { x: e.clientX, y: e.clientY });
    const c = center(), d = dist(), u = tview.w / cv.getBoundingClientRect().width;
    if (start) moved = Math.max(moved, Math.hypot(e.clientX - start.x, e.clientY - start.y));
    tview = { ...tview, x: tview.x - (c.x - last.c.x) * u, y: tview.y - (c.y - last.c.y) * u };
    if (moved >= 10 || (d && last.d)) userView = true;
    if (d && last.d) zoomAt(last.d / d, c.x, c.y); else queueDraw();
    last = { c, d };
  });
  const end = (e) => {
    if (!pts.has(e.pointerId)) return;
    pts.delete(e.pointerId);
    if (pts.size === 0) {
      if (moved < 10 && start && S.tree?.nodes) {   // tap: nearest node within 28 px
        const box = cv.getBoundingClientRect(), u = tview.w / box.width;
        const ux = tview.x + (e.clientX - box.left) * u, uy = tview.y + (e.clientY - box.top) * u;
        let best = Math.max(28 * u, 60), id = null;
        for (const n of S.tree.nodes) { const dd = Math.hypot(n.x - ux, n.y - uy); if (dd < best) { best = dd; id = n.id; } }
        S.sel = id; renderInspector(); queueDraw();
      }
      start = null;
    } else last = { c: center(), d: dist() };
  };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
  cv.addEventListener("wheel", (e) => { if (!tview) return; e.preventDefault(); userView = true; zoomAt(e.deltaY > 0 ? 1.15 : 1 / 1.15, e.clientX, e.clientY); }, { passive: false });
  cv.addEventListener("dblclick", () => { if (S.tree?.nodes) { userView = false; tview = homeView(); queueDraw(); } });
})();
$("tFit").onclick = () => { if (S.tree?.nodes) { userView = false; tview = homeView(); queueDraw(); } };
$("tAsc").onclick = () => { const a = S.tree?.nodes?.filter((n) => n.asc); if (a?.length) { userView = true; tview = fitView(a); queueDraw(); } };
const zoomBtn = (f) => { if (!tview) return; const b = cv.getBoundingClientRect(); zoomAt(f, b.left + b.width / 2, b.top + b.height / 2); };
$("tIn").onclick = () => zoomBtn(1 / 1.6);
$("tOut").onclick = () => zoomBtn(1.6);
document.querySelectorAll("[data-focus]").forEach((b) => {
  b.classList.toggle("on", b.dataset.focus === S.focus);
  b.onclick = () => {
    S.focus = b.dataset.focus; S.sug = null; localStorage.setItem("focus", S.focus);
    document.querySelectorAll("[data-focus]").forEach((x) => x.classList.toggle("on", x === b));
    loadPassives();
  };
});
function renderPointsSelect() {
  $("ptsSel").innerHTML = [2, 4, 6].map((n) => `<option value="${n}" ${n === S.pts ? "selected" : ""}>${t("up to {n} points", { n })}</option>`).join("");
}
renderPointsSelect();
$("ptsSel").onchange = (e) => { S.pts = +e.target.value; S.sug = null; loadPassives(); };
new ResizeObserver(() => queueDraw()).observe(cv);

function renderInspector() {
  const el = $("treeSide");
  const T = S.tree;
  if (!T) { el.innerHTML = `<div class="msg">${t("Loading the tree…")}</div>`; return; }
  if (T.error) { el.innerHTML = `<div class="msg err">${esc(T.error)}</div>`; return; }
  const ascPts = T.ascPoints ?? 0;
  const ws = T.weaponSetPoints || [];
  let html = `<h2>${t("Passive tree")}<span class="sub num">${t("{n} points", { n: fmt(T.points) })}</span></h2>` +
    (ws.some((x) => x > 0) ? `<div class="sub">${t("Weapon set I: {a} · weapon set II: {b}", { a: ws[0] || 0, b: ws[1] || 0 })}</div>` : "") +
    `<div class="sub">${esc(t(T.cls))}${T.asc ? ` · ${esc(t("{asc}: {n} ascendancy points", { asc: T.asc, n: ascPts }))}` : ""}</div>`;
  if (S.focus !== "none") {
    const list = sugList();
    html += `<h3>${t("Best for {what} per point", { what: S.focus === "defence" ? "EHP" : t("damage") })}</h3>`;
    if (S.ps?.busy) html += `<div class="busy-line"><span class="dot busy"></span>${t("Rating reachable nodes…")}</div>`;
    else if (S.ps?.error) html += `<div class="err">${esc(S.ps.error)}</div>`;
    else if (!list.length) html += `<div class="empty">${t("No reachable node improves this.")}</div>`;
    else html += list.map((s, i) => {
      const g = S.focus === "defence" ? s.ehpPercent : s.dpsPercent;
      return `<div class="sug ${S.sug === i ? "on" : ""}" data-i="${i}" tabindex="0"><span class="i">${i + 1}</span><span class="n">${esc(s.name)}</span>` +
        `<span class="g">${pct(g)}</span><span class="d">${s.points === 1 ? t("{n} point", { n: 1 }) : t("{n} points ", { n: s.points }).trim()}${s.via?.length ? esc(t(" · via {list}", { list: s.via.join(", ") })) : ""}` +
        `${s.attributeNodesOnPath ? t(s.attributeNodesOnPath > 1 ? " · {n} attribute nodes (+5 of your choice, not counted)" : " · {n} attribute node (+5 of your choice, not counted)", { n: s.attributeNodesOnPath }) : ""}${condNotes(s)}</span></div>`;
    }).join("");
  }
  html += extrasHtml();
  const n = S.sel != null ? byId.get(S.sel) : null;
  html += `<h3>${n ? t("Selected node") : t("Tap a node to see what it does")}</h3>`;
  if (n) {
    const ev = S.nodeEval[`${S.char}|${n.id}`];
    html += `<div class="node-info"><b>${esc(n.n || t("Node"))}</b> <span class="sub">${n.a ? t("allocated") : t("not allocated")}</span>` +
      `<div class="sd">${(n.sd || []).map(esc).join("<br>") || "–"}</div>`;
    if (ev?.busy) html += `<div class="busy-line"><span class="dot busy"></span>${t("Calculating…")}</div>`;
    else if (ev?.error) html += `<div class="err">${esc(ev.error)}</div>`;
    else if (ev) {
      const r = ev.node;
      html += r.allocated
        ? `<div>${t("Removing it frees {n} point(s): DPS {dps}, EHP {ehp}", { n: r.pointsFreedIfRemoved,
            dps: `<b class="${sign(r.dpsPercentIfRemoved)}">${pct(r.dpsPercentIfRemoved)}</b>`, ehp: `<b class="${sign(r.ehpPercentIfRemoved)}">${pct(r.ehpPercentIfRemoved)}</b>` })}</div>` +
          (r.pointsFreedIfRemoved > 1 ? `<div class="note">${t("Includes every node that is only connected through it.")}</div>` : "")
        : `<div>${t("{n} point(s) with path: DPS {dps}, EHP {ehp}", { n: r.points,
            dps: `<b class="${sign(r.dpsPercent)}">${pct(r.dpsPercent)}</b>`, ehp: `<b class="${sign(r.ehpPercent)}">${pct(r.ehpPercent)}</b>` })}</div>`;
      if (r.mana?.cost && ev.manaNow && Math.abs(manaRaw(r.mana)[0] - manaRaw(ev.manaNow)[0]) >= 0.5)
        html += `<div class="note">${esc(`${manaText(...manaRaw(r.mana))} (${t("now")}: ${manaValue(...manaRaw(ev.manaNow))})`)}</div>`;
      html += condNotes(r);
    }
    else if (n.t !== "c" && n.t !== "j" && !n.asc) html += `<button class="btn" id="evalBtn">${n.a ? t("What would removing it cost?") : t("What would it give?")}</button>`;
    html += `</div>`;
  }
  if (S.ps?.note && S.focus !== "none") html += `<div class="note">${esc(t(S.ps.note))}</div>`;
  el.innerHTML = html;
  el.querySelectorAll("[data-node]").forEach((d) => {
    const pick = () => { S.focusNode = +d.dataset.node; S.sel = S.focusNode; queueDraw(); };
    d.onclick = pick; d.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } };
  });
  el.querySelectorAll(".sug[data-i]").forEach((d) => {
    const pick = () => {
      const i = +d.dataset.i;
      S.sug = S.sug === i ? null : i;
      const s = sugList()[i];
      if (S.sug != null && s) { S.sel = s.id; const ns = s.ids.map((x) => byId.get(x)).filter(Boolean); if (ns.length) { userView = true; tview = fitView(ns, 1400); } }   // with room around the path
      renderInspector(); queueDraw();
    };
    d.onclick = pick; d.onkeydown = (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } };
  });
  const b = $("evalBtn");
  if (b) b.onclick = async () => {
    const key = `${S.char}|${n.id}`;
    S.nodeEval[key] = { busy: true }; renderInspector();
    try { S.nodeEval[key] = await call(api("passive") + "?node=" + encodeURIComponent("#" + n.id)); }
    catch (e) { S.nodeEval[key] = { error: e.message }; }
    if (S.sel === n.id) renderInspector();
  };
}

/* ---------- Character ---------- */
async function pickChar(name) {
  S.char = name; localStorage.setItem("char", name);
  $("charSub").textContent = "";
  const keepError = S.refreshing === false && S.error;  // an import error stays visible after the reload
  Object.assign(S, { ov: null, tree: null, ps: null, extras: null, sug: null, sel: null, gems: null, cmp: null, slots: null, tf: null, plan: null, quests: null, hist: null, heatData: null, error: keepError || null });
  tview = null; userView = false;
  S.buildVer = null;   // the next check takes the version this page now shows
  $("view-items").dataset.ready = "";
  renderView(); renderStatus(); loadChat();
  setBusy("Loading the build", true);
  try { S.ov = await call(api("overview")); }
  catch (e) { S.ov = { error: e.message }; }
  setBusy("Loading the build", false);
  loadHistory();
  $("charSub").textContent = S.ov.error ? "" : t("{class}, level {level}", { class: S.ov.ascendancy || t(S.ov.class), level: S.ov.level });
  renderView(); renderStatus();
  if (S.view === "tree") loadTree();
  if (S.view === "plan") loadPlan();
  if (S.view === "quests") loadQuests();
  if (S.view === "items") loadSlots();
  CR.data = null; CR.ev = null;
  if (S.view === "craft") CR.bases ? craftLoad() : loadCraft();
}
$("charSel").onchange = (e) => pickChar(e.target.value);

// Every open page (browser, widget, OBS source) follows the build: when it changed (Reload in any page, an import
// from elsewhere, Path of Building saving the file, quest progress), the data is loaded again in place,
// without reloading the page and without blanking what is shown meanwhile.
async function refreshInPlace() {
  const keep = userView ? tview : null;
  let ov, tree = null;
  try { ov = await call(api("overview")); } catch { return; }
  if (S.tree && !S.tree.error) { try { tree = await call(api("tree")); } catch { /* keep the old tree */ } }
  Object.assign(S, { ov, ps: null, extras: null, sug: null, gems: null, slots: null, tf: null, plan: null, quests: null, hist: null, heatData: null });
  if (tree && tree.version === S.tree.version) {
    S.tree = tree; byId = new Map(tree.nodes.map((n) => [n.id, n]));
    tview = keep;                      // null: centred on the allocated passives again (homeView)
    loadPassives(); loadHeat();
  } else if (S.tree) { S.tree = null; tview = null; if (S.view === "tree") loadTree(); }
  $("charSub").textContent = ov.error ? "" : t("{class}, level {level}", { class: ov.ascendancy || t(ov.class), level: ov.level });
  loadHistory(); renderView(); renderStatus(); queueDraw();
  if (S.view === "plan") loadPlan();
  if (S.view === "quests") loadQuests();
  if (S.view === "items") loadSlots();
  CR.data = null; CR.ev = null;
  if (S.view === "craft") CR.bases ? craftLoad() : loadCraft();
}
setInterval(async () => {
  if (!S.char || S.refreshing || S.busy.size) return;
  try {
    const v = await call(api("version")), key = `${v.build}|${v.quests}`;
    if (S.buildVer == null) S.buildVer = key;
    else if (key !== S.buildVer) { S.buildVer = key; await refreshInPlace(); }
  } catch { /* server restarting */ }
}, 3000);
function fillChars(selected) {
  $("charSel").innerHTML = S.chars.map((c) => `<option>${esc(c)}</option>`).join("");
  if (selected) $("charSel").value = selected;
}

/* ---------- Add a character from a build saved in Path of Building ---------- */
const AD = { builds: null, sel: null, name: "", edited: false, filter: "", error: "", busy: false, mode: "game", poe: "" };
const slug = (n) => n.replace(/[^\w\- ]/g, "").replace(/\s+/g, " ").trim().slice(0, 64) || "character";
async function openAddChar() {
  Object.assign(AD, { builds: null, sel: null, name: "", edited: false, filter: "", error: "", busy: false, mode: "game", poe: "" });
  $("addDlg").showModal(); renderAddChar();
  try { AD.builds = await call("/api/builds"); } catch (e) { AD.error = e.message; AD.builds = { builds: [], dirs: [] }; }
  renderAddChar();
}
// Two ways: import a character from the game by its name (PoE API, login from Path of Building), or link a saved PoB build
function renderAddChar() {
  const d = $("addDlg");
  if (AD.mode === "game") return renderAddFromGame(d);
  const b = AD.builds;
  const q = AD.filter.toLowerCase();
  const list = b ? b.builds.filter((x) => !q || `${x.name} ${x.class} ${x.ascendancy || ""} ${x.folder}`.toLowerCase().includes(q)) : [];
  const date = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
  d.innerHTML = `<div class="sh-head"><h2 id="addTitle">${t("Add character")}</h2>${addTabs()}` +
      `<div class="sub" style="white-space:normal">${t("Pick a build you saved in Path of Building. The assistant always reads its current state, so after a re-import saving in PoB is enough.")}</div></div>` +
    `<div class="sh-body">` +
      (!b ? `<div class="busy-line"><span class="dot busy"></span>${t("Looking for saved builds…")}</div>` :
        (b.builds.length > 6 ? `<input type="text" id="adFilter" placeholder="${t("Search")}" value="${esc(AD.filter)}">` : "") +
        (list.length ? `<div class="build-list" role="listbox">${list.map((x) =>
          `<button class="build ${AD.sel === x.path ? "on" : ""}" data-p="${esc(x.path)}" role="option" aria-selected="${AD.sel === x.path}">` +
          `<span class="n">${esc(x.name)}</span><span class="tag">${x.character ? esc(t("used by {name}", { name: x.character })) : ""}</span>` +
          `<span class="d">${esc([x.ascendancy || x.class, x.level ? t("level {n}", { n: x.level }) : "", date(x.modified), x.folder].filter(Boolean).join(" · "))}</span></button>`).join("")}</div>`
          : `<div class="empty">${esc(t("No saved builds found. Save the character in Path of Building first. Searched: {dirs}", { dirs: b.dirs.join(", ") || "–" }))}</div>`)) +
      (AD.sel ? `<label class="sub" style="display:grid;gap:4px;margin:6px 0 4px;white-space:normal">${t("Name in the assistant")}<input type="text" id="adName" value="${esc(AD.name)}" maxlength="64"></label>` : "") +
    `</div>` +
    `<div class="sh-foot"><span class="err">${esc(AD.error)}</span><button class="btn" id="adCancel">${t("Cancel")}</button>` +
      `<button class="btn primary" id="adGo" ${AD.sel && AD.name.trim() && !AD.busy ? "" : "disabled"}>${t("Add")}</button></div>`;
  d.querySelectorAll(".build").forEach((el) => (el.onclick = () => {
    AD.sel = el.dataset.p;
    if (!AD.edited) AD.name = slug(b.builds.find((x) => x.path === AD.sel)?.name || "");
    AD.error = ""; renderAddChar(); $("adName")?.focus();
  }));
  const f = $("adFilter");
  if (f) f.oninput = () => { AD.filter = f.value; renderAddChar(); const g = $("adFilter"); g.focus(); g.setSelectionRange(g.value.length, g.value.length); };
  const n = $("adName");
  if (n) n.oninput = () => { AD.name = n.value; AD.edited = true; $("adGo").disabled = !(AD.sel && AD.name.trim()); };
  $("adCancel").onclick = () => d.close();
  $("adGo").onclick = addChar;
  bindAddTabs();
}
function addTabs() {
  return `<div class="seg" role="tablist" style="margin:8px 0 6px">` +
    [["game", "From the game"], ["pob", "From a PoB build"]].map(([m, l]) =>
      `<button role="tab" data-mode="${m}" aria-selected="${AD.mode === m}" class="${AD.mode === m ? "on" : ""}">${t(l)}</button>`).join("") + `</div>`;
}
function bindAddTabs() {
  $("addDlg").querySelectorAll("[data-mode]").forEach((b) => (b.onclick = () => { AD.mode = b.dataset.mode; AD.error = ""; renderAddChar(); }));
}
function renderAddFromGame(d) {
  d.innerHTML = `<div class="sh-head"><h2 id="addTitle">${t("Add character")}</h2>${addTabs()}` +
      `<div class="sub" style="white-space:normal">${t("Imports the character from the official PoE API with the login of Path of Building. Log in once in Path of Building first (Import tab).")}</div></div>` +
    `<div class="sh-body"><div class="form">` +
      `<label>${t("Character name in game")}<input type="text" id="adPoe" value="${esc(AD.poe)}" maxlength="64" autocomplete="off"></label>` +
      `<label>${t("Name in the assistant")}<input type="text" id="adName" value="${esc(AD.name)}" maxlength="64"></label>` +
    `</div>${AD.busy ? `<div class="busy-line"><span class="dot busy"></span>${t("Importing the character…")}</div>` : ""}</div>` +
    `<div class="sh-foot"><span class="err">${esc(AD.error)}</span><button class="btn" id="adCancel">${t("Cancel")}</button>` +
      `<button class="btn primary" id="adGo" ${AD.poe.trim() && AD.name.trim() && !AD.busy ? "" : "disabled"}>${t("Import")}</button></div>`;
  const ok = () => { $("adGo").disabled = !(AD.poe.trim() && AD.name.trim()) || AD.busy; };
  $("adPoe").oninput = (e) => { AD.poe = e.target.value; if (!AD.edited) { AD.name = slug(AD.poe.replace(/_+$/, "")); $("adName").value = AD.name; } ok(); };
  $("adName").oninput = (e) => { AD.name = e.target.value; AD.edited = true; ok(); };
  $("adCancel").onclick = () => d.close();
  $("adGo").onclick = addChar;
  bindAddTabs();
  if (!AD.busy) $("adPoe").focus();
}
async function addChar() {
  AD.busy = true; AD.error = ""; renderAddChar();
  try {
    const r = await call("/api/characters", AD.mode === "game" ? { name: AD.name.trim(), poeCharacter: AD.poe.trim() } : { name: AD.name.trim(), build: AD.sel });
    S.chars = r.characters; fillChars(r.created);
    $("addDlg").close();
    pickChar(r.created);
  } catch (e) { AD.error = e.message; AD.busy = false; renderAddChar(); }
}
$("addCharBtn").onclick = openAddChar;
// Reload: re-import the character first if its character.toml has a refresh_url, then read the build again
$("reloadBtn").onclick = async () => {
  if (!S.char || S.refreshing) return;
  S.refreshing = true; $("reloadBtn").disabled = true; S.error = null;
  setBusy("Importing the character", true);
  try {
    const r = await call(api("refresh"), {});
    S.notice = r.imported ? (r.changes.length ? t("Imported: {list}", { list: r.changes.join(", ") }) : t("Imported, no changes"))
      : (r.buildChanged ? "" : t("Build file unchanged"));
    const skipped = r.importInfo?.skipped || [];
    if (skipped.length) S.error = t("Path of Building left out items it cannot place, so they are missing from every number: {list}", { list: skipped.join("; ") });
  } catch (e) { S.error = e.message; }
  setBusy("Importing the character", false);
  S.refreshing = false; $("reloadBtn").disabled = false;
  pickChar(S.char).then(() => { if (S.notice) { showNotice(S.notice); S.notice = null; } });
};
function showNotice(text) {
  const el = document.querySelector(".status .state");
  if (el) el.innerHTML = `<span class="dot ok"></span>${esc(text)}`;
  clearTimeout(showNotice.t); showNotice.t = setTimeout(renderStatus, 12000);
}

// Path of Building updates itself in the server (game data comes from it): show it, and recalculate after one
const POB_BUSY = "Updating Path of Building";
function pobStatus(p) {
  if (!p) return;
  const was = S.pob; S.pob = p;
  p.state === "updating" ? S.busy.add(POB_BUSY) : S.busy.delete(POB_BUSY);
  if (p.state === "waiting") S.notice = t("A Path of Building update is ready. Close Path of Building so it can be installed.");
  if (was && p.updated && p.updated !== was.updated) {
    S.notice = t("Path of Building was updated to {v}. All numbers are recalculated.", { v: p.current });
    if (S.char) pickChar(S.char);
  }
  renderStatus();
}
// The tool updates itself from GitHub and restarts: load the new page once the server runs the new version
function toolStatus(tl) {
  if (!tl) return;
  if (!S.toolVersion) S.toolVersion = tl.current;
  else if (tl.current && S.toolVersion && tl.current !== S.toolVersion) { location.reload(); return; }
  if (tl.restarting) S.notice = t("The assistant was updated and restarts…");
  else if (tl.updated) S.notice = t("The assistant was updated. Run restart.cmd to use the new version.");
  renderStatus();
}
setInterval(async () => {
  try { const r = await call("/api/characters"); toolStatus(r.tool); pobStatus(r.pob); } catch { /* server restarting */ }
}, 60000);
async function init() {
  renderStatus();
  try {
    const r = await call("/api/characters");
    toolStatus(r.tool); pobStatus(r.pob);
    S.chars = r.characters;
    setLanguage(r.language);
    renderPointsSelect();
    $("chatModel").textContent = t("{model} · answers in {lang}", { model: r.model, lang: LANG === "de" ? "Deutsch" : r.language });
  } catch (e) {
    S.error = e.message; renderStatus();
    $("view-overview").innerHTML = `<div class="msg err">${esc(e.message)}</div>`; document.body.dataset.v = "overview";
    return;
  }
  if (!S.chars.length) {
    document.body.dataset.v = "overview";
    $("view-overview").innerHTML = `<div class="msg">${esc(t("No characters yet."))}<br><br><button class="btn primary" id="firstChar">${t("Add character")}</button></div>`;
    $("firstChar").onclick = openAddChar;
    return;
  }
  fillChars();
  const saved = localStorage.getItem("char");
  const name = S.chars.includes(saved) ? saved : S.chars[0];
  $("charSel").value = name;
  show(location.hash.slice(1) || localStorage.getItem("view") || "overview");
  pickChar(name);
}
window.addEventListener("hashchange", () => show(location.hash.slice(1)));

/* ---------- Tree: heat map and node search ---------- */
S.heat = localStorage.getItem("heat") === "1";
$("tHeat").setAttribute("aria-pressed", String(S.heat));
async function loadHeat() {
  if (!S.heat || !S.char) { queueDraw(); return; }
  const key = `${S.char}|${S.pts}`;
  if (S.heatData?.key === key) { queueDraw(); return; }
  S.heatData = { key };
  setBusy("Rating every reachable node", true);
  try { S.heatData = { key, ...(await call(api("power") + "?max_points=" + S.pts)) }; } catch (e) { S.error = e.message; }
  setBusy("Rating every reachable node", false);
  queueDraw();
}
$("tHeat").onclick = () => {
  S.heat = !S.heat; localStorage.setItem("heat", S.heat ? "1" : "0");
  $("tHeat").setAttribute("aria-pressed", String(S.heat)); loadHeat(); queueDraw();
};
$("ptsSel").addEventListener("change", () => { if (S.heat) loadHeat(); });
function focusNode(id) {
  S.sel = id; S.focusNode = id;
  if (S.view !== "tree") show("tree"); else { renderInspector(); queueDraw(); }
}
function findNodes(q, limit = 12) {
  if (!S.tree?.nodes || !q) return [];
  q = q.toLowerCase();
  const seen = new Set(), res = [];
  // Notables and keystones first, then other named nodes; one entry per name
  const rank = (n) => (n.t === "k" ? 0 : n.t === "s" ? 1 : n.t === "j" ? 3 : 2);
  for (const n of [...S.tree.nodes].filter((n) => n.n && n.n.toLowerCase().includes(q)).sort((a, b) => rank(a) - rank(b) || a.n.localeCompare(b.n))) {
    const k = n.n + (n.t === "s" || n.t === "k" ? n.id : "");
    if (seen.has(n.n) && n.t !== "s" && n.t !== "k") continue;
    seen.add(n.n); res.push(n);
    if (res.length >= limit) break;
  }
  return res;
}
const nodeKind = (n) => t({ k: "Keystone", s: "Notable", j: "Jewel socket" }[n.t] || "Passive");
$("nodeSearch").oninput = () => {
  const list = findNodes($("nodeSearch").value.trim(), 10), box = $("nodeResults");
  box.innerHTML = list.map((n) => `<button class="cmdk-item" data-id="${n.id}"><span>${esc(n.n)}</span><span class="sub">${nodeKind(n)}${n.a ? " · " + t("allocated") : ""}</span></button>`).join("");
  box.classList.toggle("open", list.length > 0);
  box.querySelectorAll("[data-id]").forEach((b) => (b.onclick = () => { box.classList.remove("open"); $("nodeSearch").value = ""; focusNode(+b.dataset.id); }));
};
$("nodeSearch").onkeydown = (e) => {
  if (e.key === "Enter") { const first = $("nodeResults").querySelector("[data-id]"); if (first) first.click(); }
  if (e.key === "Escape") { $("nodeResults").classList.remove("open"); e.target.blur(); }
};

/* ---------- Ctrl+K: search views, actions, characters, passive nodes and stats, or ask the assistant ---------- */
const CK = { items: [], index: 0 };
function paletteItems(q) {
  const ql = q.toLowerCase(), hit = (s) => !ql || s.toLowerCase().includes(ql), out = [];
  const add = (group, label, sub, run) => { if (hit(label) || (sub && hit(sub))) out.push({ group, label, sub, run }); };
  [["overview", "Overview"], ["tree", "Tree"], ["items", "Items"], ["gems", "Gems"], ["plan", "Plan"], ["quests", "Quests"], ["chat", "Assistant"]]
    .forEach(([v, l]) => add(t("Views"), t(l), "", () => show(v)));
  add(t("Actions"), t("Reload"), t("Reload the build file"), () => $("reloadBtn").click());
  add(t("Actions"), t("Add character"), "", openAddChar);
  add(t("Actions"), t("New conversation"), t("Assistant"), () => $("chatReset").click());
  S.chars.filter((c) => c !== S.char).forEach((c) => add(t("Characters"), c, "", () => { fillChars(c); pickChar(c); }));
  if (ql.length >= 2) {
    findNodes(q, 8).forEach((n) => out.push({ group: t("Passive tree"), label: n.n, sub: nodeKind(n), run: () => focusNode(n.id) }));
    Object.entries(STAT_NAMES).filter(([k]) => S.ov?.stats?.[k] != null).forEach(([k, name]) => {
      if (hit(t(name))) out.push({ group: t("Stats"), label: t(name), sub: fmt(S.ov.stats[k], S.ov.stats[k] % 1 ? 1 : 0), run: () => show("overview") });
    });
  }
  if (q.trim()) out.push({ group: t("Assistant"), label: t("Ask: “{q}”", { q }), sub: "", run: () => { show("chat"); $("chatText").value = q; sendChat(); } });
  return out.slice(0, 40);
}
function renderPalette() {
  const q = $("cmdkInput").value;
  CK.items = paletteItems(q); CK.index = Math.min(CK.index, Math.max(0, CK.items.length - 1));
  let last = "", html = "";
  CK.items.forEach((it, i) => {
    if (it.group !== last) { html += `<div class="cmdk-group">${esc(it.group)}</div>`; last = it.group; }
    html += `<button class="cmdk-item ${i === CK.index ? "on" : ""}" data-i="${i}" role="option" aria-selected="${i === CK.index}"><span>${esc(it.label)}</span><span class="sub">${esc(it.sub || "")}</span></button>`;
  });
  $("cmdkList").innerHTML = html || `<div class="empty" style="padding:12px">${t("Nothing found")}</div>`;
  $("cmdkList").querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => runPalette(+b.dataset.i)));
  $("cmdkList").querySelector(".on")?.scrollIntoView({ block: "nearest" });
}
function runPalette(i) { const it = CK.items[i]; $("cmdk").close(); if (it) it.run(); }
function openPalette() {
  if (!S.char) return;
  if (!S.tree) loadTree();   // so passive nodes can be found
  $("cmdkInput").value = ""; CK.index = 0; $("cmdk").showModal(); renderPalette(); $("cmdkInput").focus();
}
$("cmdkInput").oninput = () => { CK.index = 0; renderPalette(); };
$("cmdkInput").onkeydown = (e) => {
  if (e.key === "ArrowDown") { e.preventDefault(); CK.index = Math.min(CK.index + 1, CK.items.length - 1); renderPalette(); }
  if (e.key === "ArrowUp") { e.preventDefault(); CK.index = Math.max(CK.index - 1, 0); renderPalette(); }
  if (e.key === "Enter") { e.preventDefault(); runPalette(CK.index); }
};
$("cmdkBtn").onclick = openPalette;
window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("cmdk").open ? $("cmdk").close() : openPalette(); }
});
init();
