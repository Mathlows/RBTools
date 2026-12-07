/* RB Tools — interface. Pas de framework : chaque vue est une fonction qui remplit #view. */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const pl = (n, s, p = s.split(" ").map((w) => w + "s").join(" ")) => `${n} ${n > 1 ? p : s}`;
const view = $("#view");
const player = $("#player");
let STATUS = {};

// ------------------------------------------------------------------ utilitaires
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
function size(n) {
  n = Number(n) || 0;
  const u = ["o", "Ko", "Mo", "Go", "To"]; let i = 0;
  while (Math.abs(n) >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return i ? `${n.toFixed(1)} ${u[i]}` : `${n} o`;
}
function dur(s) {
  s = Number(s) || 0;
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = Math.floor(s % 60);
  return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m}:${String(sec).padStart(2, "0")}`;
}
function h(html) { const t = document.createElement("template"); t.innerHTML = html.trim(); return t.content.firstElementChild; }

let busyCount = 0;
function busy(on) {
  busyCount += on ? 1 : -1;
  $("#busy").classList.toggle("hidden", busyCount <= 0);
}
async function api(method, url, body) {
  const opt = { method, headers: { "X-RBTools": "1" } };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  // Si une modification dure plus de 0,4 s : écran « en cours » pour éviter de cliquer partout.
  let shown = false;
  const timer = method !== "GET" ? setTimeout(() => { shown = true; busy(true); }, 400) : null;
  let r;
  try { r = await fetch(url, opt); } finally { clearTimeout(timer); if (shown) busy(false); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) {
    const msg = data.error || `Erreur ${r.status}`;
    toast(msg, "err");
    if (data.rekordbox_running) refreshStatus();
    throw new Error(msg);
  }
  return data;
}
const GET = (u) => api("GET", u);
const POST = (u, b = {}) => api("POST", u, b);

function toast(msg, kind = "") {
  const el = h(`<div class="toast ${kind}">${esc(msg)}</div>`);
  $("#toasts").append(el);
  setTimeout(() => el.remove(), kind === "err" ? 9000 : 5000);
}

function confirmBox(html, okLabel = "Confirmer", danger = true) {
  return new Promise((resolve) => {
    $("#modal-body").innerHTML = html;
    const ok = $("#modal-ok");
    ok.textContent = okLabel; ok.className = "btn " + (danger ? "danger" : "");
    $("#modal").classList.remove("hidden");
    const done = (v) => { $("#modal").classList.add("hidden"); ok.onclick = null; $("#modal-cancel").onclick = null; resolve(v); };
    ok.onclick = () => done(true);
    $("#modal-cancel").onclick = () => done(false);
  });
}

async function runJob(job, box) {
  box.innerHTML = `<div class="card"><div class="row spread"><b>${esc(job.name)}</b>
    <button class="btn ghost small">Annuler</button></div><div class="progress"><div style="width:3%"></div></div><div class="muted msg">Démarrage…</div></div>`;
  $("button", box).onclick = () => POST(`/api/jobs/${job.id}/cancel`);
  while (true) {
    await new Promise((r) => setTimeout(r, 300));
    const j = await GET(`/api/jobs/${job.id}`);
    $(".progress > div", box).style.width = j.total ? `${(100 * j.done) / j.total}%` : "30%";
    $(".msg", box).textContent = j.message || "";
    if (j.status === "done") { box.innerHTML = ""; return j.result; }
    if (j.status === "error") { box.innerHTML = ""; toast(j.error, "err"); throw new Error(j.error); }
    if (j.status === "cancelled") { box.innerHTML = ""; toast("Annulé"); throw new Error("cancelled"); }
  }
}

// --- lecteur audio (bouton ▶ dans les listes)
let playingBtn = null;
function playBtn(id) { return `<button class="play" data-play="${esc(id)}" title="Écouter">▶</button>`; }
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-play]");
  if (!b) return;
  if (playingBtn === b && !player.paused) { player.pause(); return; }
  player.src = `/api/audio/${encodeURIComponent(b.dataset.play)}`;
  player.onloadedmetadata = () => { if (player.duration > 60) player.currentTime = player.duration * 0.3; };
  player.play().catch(() => toast("Lecture impossible dans le navigateur (format ?)", "err"));
  if (playingBtn) { playingBtn.classList.remove("on"); playingBtn.textContent = "▶"; }
  playingBtn = b; b.classList.add("on"); b.textContent = "❚❚";
});
player.addEventListener("pause", () => { if (playingBtn) { playingBtn.classList.remove("on"); playingBtn.textContent = "▶"; } });

function trackCell(t) {
  return `<div class="t-title">${esc(t.title || t.filename)}</div><div class="t-artist">${esc(t.artist || "—")}</div>`;
}
function fmtBadge(t) {
  const lossless = [".wav", ".flac", ".aif", ".aiff"].includes(t.ext);
  const cls = lossless ? "blue" : t.bitrate >= 315 ? "ok" : t.bitrate ? "warn" : "";
  return `<span class="badge ${cls}">${esc(t.filetype)}${!lossless && t.bitrate ? " " + t.bitrate : ""}</span>`;
}
function lifeBadges(t) {
  let b = "";
  b += t.plays ? `<span class="badge ok">${t.plays} lecture${t.plays > 1 ? "s" : ""}</span>` : `<span class="badge">jamais joué</span>`;
  const cues = t.hotcues + t.memcues;
  b += cues ? `<span class="badge ok">${cues} cue${cues > 1 ? "s" : ""}</span>` : `<span class="badge">0 cue</span>`;
  b += t.playlists.length ? `<span class="badge ok" title="${esc(t.playlists.join(", "))}">${t.playlists.length} playlist${t.playlists.length > 1 ? "s" : ""}</span>` : `<span class="badge">0 playlist</span>`;
  if (!t.exists) b += `<span class="badge bad">fichier manquant</span>`;
  return b;
}

/* Liste de morceaux avec cases à cocher. cols = [{h, f: (t) => html}] */
function trackTable(rows, cols, { selectable = true, checked = false, key = (t) => t.id } = {}) {
  const el = h(`<div><table><thead><tr>${selectable ? `<th style="width:30px"><input type="checkbox" class="all" ${checked ? "checked" : ""}></th>` : ""}
    ${cols.map((c) => `<th>${c.h}</th>`).join("")}</tr></thead><tbody></tbody></table></div>`);
  const tb = $("tbody", el);
  tb.innerHTML = rows.map((t, i) => `<tr>${selectable ? `<td><input type="checkbox" class="sel" data-i="${i}" ${checked ? "checked" : ""}></td>` : ""}
    ${cols.map((c) => `<td class="${c.cls || ""}">${c.f(t)}</td>`).join("")}</tr>`).join("");
  if (selectable) $(".all", el).onchange = (e) => { $$(".sel", el).forEach((c) => (c.checked = e.target.checked)); el.dispatchEvent(new Event("change")); };
  el.selected = () => $$(".sel", el).filter((c) => c.checked).map((c) => rows[c.dataset.i]);
  el.keys = () => el.selected().map(key);
  if (!rows.length) el.innerHTML = `<div class="empty">Rien à signaler 🎉</div>`;
  return el;
}

// ------------------------------------------------------------------ navigation
const VIEWS = {};
const NAV = [
  ["Général", [["home", "Accueil"]]],
  ["Faire de la place", [["duplicates", "Doublons"], ["smash", "SMASH or PASS"], ["convert", "Conversion MP3"], ["orphans", "Fichiers orphelins"]]],
  ["Réparer", [["missing", "Fichiers manquants"], ["quality", "Qualité audio"], ["analysis", "Analyse / BPM"]]],
  ["Ranger", [["tags", "Nettoyage des tags"], ["rename", "Renommer / ranger"], ["playlists", "Playlists"]]],
  ["Explorer", [["stats", "Statistiques"], ["usb", "Clé USB"], ["wishlist", "Wishlist"]]],
  ["", [["settings", "Réglages"]]],
];
function buildNav() {
  $("#nav").innerHTML = NAV.map(([g, items]) => `${g ? `<div class="nav-group">${g}</div>` : "<br>"}` +
    items.map(([id, label]) => `<a class="nav-item" data-view="${id}" href="#${id}">${label}</a>`).join("")).join("");
}
async function route() {
  const id = location.hash.slice(1) || "home";
  $$(".nav-item").forEach((a) => a.classList.toggle("active", a.dataset.view === id));
  view.innerHTML = "";
  document.onkeydown = null;
  try { await (VIEWS[id] || VIEWS.home)(); } catch (e) { console.error(e); if (!view.innerHTML) view.innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}
window.addEventListener("hashchange", route);

async function refreshStatus() {
  try { STATUS = await GET("/api/status"); } catch { return; }
  const b = $("#banner");
  if (!STATUS.ok) {
    b.className = "banner err";
    b.innerHTML = `Base Rekordbox introuvable : ${esc(STATUS.error || "")} — renseigne le chemin dans <a href="#settings">Réglages</a>.`;
  } else if (STATUS.rekordbox_running) {
    b.className = "banner";
    b.textContent = "Rekordbox est ouvert : la lecture marche, mais ferme Rekordbox avant toute modification (suppression, fusion, conversion…).";
  } else b.className = "banner hidden";
  $("#side-foot").innerHTML = STATUS.ok ? `${STATUS.tracks} morceaux<br>Sauvegardes : ${STATUS.backups.length} (${size(STATUS.backups_size)})` : "";
}
setInterval(refreshStatus, 6000);

function header(title, sub) { view.append(h(`<div><h1>${title}</h1><p class="sub">${sub}</p></div>`)); }

// ------------------------------------------------------------------ Accueil
VIEWS.home = async () => {
  await refreshStatus();
  const s = STATUS;
  header("RB Tools", "Range ta bibliothèque Rekordbox 6 / 7 et récupère de la place. Avant chaque modification, la base est sauvegardée automatiquement ; les fichiers supprimés vont dans la corbeille.");
  if (!s.ok) return;
  const st = await GET("/api/stats");
  view.append(h(`<div class="cards">
    <div class="stat"><div class="v">${st.count}</div><div class="l">morceaux</div></div>
    <div class="stat"><div class="v">${size(st.size)}</div><div class="l">sur le disque</div></div>
    <div class="stat"><div class="v">${dur(st.duration)}</div><div class="l">de musique</div></div>
    <div class="stat"><div class="v">${st.never_played}</div><div class="l">jamais joués</div></div>
    <div class="stat"><div class="v">${st.missing}</div><div class="l">fichiers manquants</div></div></div>`));
  const card = h(`<div class="card"><div class="row spread"><div><b>Sauvegardes de la base</b>
    <div class="muted">Seule la base (master.db, ${size(s.db_size)}) est copiée, jamais la musique. On garde les ${s.settings.backup_keep} dernières : ${size(s.backups_size)} au total.</div></div>
    <button class="btn ghost" id="bk">Sauvegarder maintenant</button></div><div id="bk-list"></div>
    <div class="muted" style="margin-top:8px;font-size:12px">Base : ${esc(s.db_path)}</div></div>`);
  view.append(card);
  const list = $("#bk-list", card);
  list.append(trackTable(s.backups, [
    { h: "Date", f: (b) => esc(b.name.replace(/^(\d{4}-\d\d-\d\d)_(\d\d)-(\d\d)-(\d\d).*/, "$1 à $2:$3:$4")) },
    { h: "Raison", f: (b) => esc(b.reason) },
    { h: "Taille", f: (b) => size(b.size) },
    { h: "", f: (b) => `<button class="btn ghost small" data-restore="${esc(b.name)}">Restaurer</button>` },
  ], { selectable: false }));
  $("#bk", card).onclick = async () => { await POST("/api/backups/create"); toast("Sauvegarde créée", "ok"); route(); };
  list.onclick = async (e) => {
    const n = e.target.dataset.restore; if (!n) return;
    if (!(await confirmBox(`Restaurer la base du <b>${esc(n)}</b> ?<br><br>L'état actuel est sauvegardé avant. Les fichiers déjà envoyés à la corbeille ne reviennent pas tout seuls : récupère-les depuis la corbeille si besoin.`, "Restaurer"))) return;
    await POST("/api/backups/restore", { name: n }); toast("Base restaurée", "ok"); route();
  };
};

// ------------------------------------------------------------------ Doublons
VIEWS.duplicates = async () => {
  header("Finder de doublons", "Morceaux identiques (même artiste + titre, durée proche). Par défaut, RB Tools garde dans chaque groupe la version avec le plus de vécu (cues, lectures, playlists), puis la meilleure qualité. Utilise les filtres pour choisir quelle version garder et quelles versions cocher.");
  const box = h(`<div class="muted">Recherche…</div>`); view.append(box);
  const groups = await GET("/api/duplicates");
  box.remove();
  if (!groups.length) { view.append(h(`<div class="empty">Aucun doublon trouvé 🎉</div>`)); return; }
  for (const g of groups) for (const m of g.members) m.rm = false;
  const all = groups.flatMap((g) => g.members);
  const formats = [...new Set(all.map((m) => m.filetype))].sort();
  const LOSSLESS = [".wav", ".flac", ".aif", ".aiff"];
  const quality = (m) => (LOSSLESS.includes(m.ext) ? 1000 : Math.min(m.bitrate || 0, 320));
  const life = (m) => m.hotcues * 3 + m.memcues + m.plays * 2 + m.playlists.length * 3 + m.mytags + (m.rating > 0 ? 1 : 0);
  const added = (m) => m.added || "9999";

  // ---------------- panneau de filtres
  const fmtChecks = formats.map((f) => `<label class="chk"><input type="checkbox" class="f-fmt" value="${esc(f)}"> ${esc(f)}</label>`).join(" ");
  const panel = h(`<div class="card">
    <b>1. Version à garder dans chaque groupe</b>
    <div class="row" style="margin:8px 0 14px">
      <select id="k-rule">
        <option value="life">Celle qui a le plus de vécu (recommandé)</option>
        <option value="quality">La meilleure qualité</option>
        <option value="plays">La plus jouée</option>
        <option value="old">La plus ancienne dans la collection</option>
        <option value="new">La plus récente dans la collection</option>
        <option value="small">Le plus petit fichier</option>
      </select>
      <span class="muted">Format prioritaire :</span>
      <select id="k-fmt"><option value="">aucun</option>${formats.map((f) => `<option>${esc(f)}</option>`).join("")}</select>
      <button class="btn ghost" id="k-apply">Appliquer à tous les groupes</button>
    </div>
    <b>2. Versions à cocher pour suppression</b> <span class="muted">(toutes les conditions remplies doivent être vraies ; la version gardée n'est jamais cochée)</span>
    <div class="grid2" style="margin:8px 0">
      <div><span class="muted">Formats :</span> ${fmtChecks} <span class="muted">(aucun coché = tous)</span></div>
      <div class="row"><span class="muted">Lectures :</span>
        <select id="f-plays-op"><option value="">peu importe</option><option value="le">au plus</option><option value="ge">au moins</option></select>
        <input type="number" id="f-plays" min="0" value="0" style="width:80px"></div>
      <div class="row"><span class="muted">Cues :</span>
        <select id="f-cues"><option value="">peu importe</option><option value="none">sans cue</option><option value="some">avec cues</option></select>
        <span class="muted">Playlists :</span>
        <select id="f-pl"><option value="">peu importe</option><option value="none">dans aucune playlist</option><option value="some">dans au moins une</option></select></div>
      <div class="row"><span class="muted">Débit inférieur à</span><input type="number" id="f-br" min="0" placeholder="kbps" style="width:80px">
        <span class="muted">Fichier :</span>
        <select id="f-exists"><option value="">peu importe</option><option value="missing">manquant</option><option value="present">présent</option></select></div>
      <div class="row"><span class="muted">Chemin contient :</span><input type="text" id="f-path" placeholder="ex. Downloads" style="flex:1"></div>
      <div class="row"><span class="muted">Qualité vs version gardée :</span>
        <select id="f-vs"><option value="">peu importe</option><option value="worse">moins bonne</option><option value="same">identique ou moins bonne</option></select>
        <label class="chk" title="Jamais jouées, sans cue et dans aucune playlist"><input type="checkbox" id="f-safe"> versions sans vécu uniquement</label></div>
    </div>
    <div class="row"><button class="btn" id="f-check">Cocher les versions correspondantes</button>
      <button class="btn ghost" id="f-uncheck">Décocher les correspondantes</button>
      <button class="btn ghost" id="f-clear">Tout décocher</button>
      <span class="muted" id="f-count"></span></div>
  </div>`);
  const bar = h(`<div class="toolbar"><div class="row spread"><div class="row">
      <span id="sum"></span>
      <select id="show"><option value="all">Afficher tous les groupes</option><option value="checked">Seulement les groupes avec des cases cochées</option><option value="safe">Seulement les groupes sans risque</option></select>
      <label class="chk" title="La version gardée récupère playlists, historique, My Tags, compteur de lectures et (si elle n'en a pas) les cues des doublons"><input type="checkbox" id="merge" checked> Fusionner avant de supprimer</label>
    </div><div class="row"><button class="btn ghost" id="quick" title="Coche, dans tous les groupes, les versions jamais jouées, sans cue et dans aucune playlist (jamais la version gardée)">Cocher les versions sans vécu</button>
      <button class="btn danger" id="del">Supprimer la sélection</button></div></div></div>`);
  const list = h(`<div></div>`);
  view.append(panel, bar, list);

  // ---------------- logique des filtres
  function matches(m, g) {
    if (m.keep) return false;
    const keeper = g.members.find((x) => x.keep);
    if ($("#f-safe").checked && !m.disposable) return false;
    const fm = $$(".f-fmt:checked", panel).map((c) => c.value);
    if (fm.length && !fm.includes(m.filetype)) return false;
    const op = $("#f-plays-op").value, n = Number($("#f-plays").value) || 0;
    if (op === "le" && m.plays > n) return false;
    if (op === "ge" && m.plays < n) return false;
    const cues = m.hotcues + m.memcues;
    if ($("#f-cues").value === "none" && cues) return false;
    if ($("#f-cues").value === "some" && !cues) return false;
    if ($("#f-pl").value === "none" && m.playlists.length) return false;
    if ($("#f-pl").value === "some" && !m.playlists.length) return false;
    const br = Number($("#f-br").value);
    if (br && (LOSSLESS.includes(m.ext) || !m.bitrate || m.bitrate >= br)) return false;
    if ($("#f-exists").value === "missing" && m.exists) return false;
    if ($("#f-exists").value === "present" && !m.exists) return false;
    const p = $("#f-path").value.trim().toLowerCase();
    if (p && !m.path.toLowerCase().includes(p)) return false;
    if ($("#f-vs").value === "worse" && !(quality(m) < quality(keeper))) return false;
    if ($("#f-vs").value === "same" && !(quality(m) <= quality(keeper))) return false;
    return true;
  }
  const matching = () => groups.flatMap((g) => g.members.filter((m) => matches(m, g)));
  function updateCount() { $("#f-count").textContent = `${pl(matching().length, "version correspond", "versions correspondent")} aux critères`; }
  $$("input, select", panel).forEach((el) => el.addEventListener("input", updateCount));
  $("#f-check").onclick = () => {
    const ms = matching();
    if (!ms.length) return toast("Aucune version ne correspond à ces critères (la version gardée n'est jamais cochée).");
    ms.forEach((m) => (m.rm = true)); render();
    toast(`${pl(ms.length, "version cochée", "versions cochées")}`, "ok");
  };
  $("#f-uncheck").onclick = () => { matching().forEach((m) => (m.rm = false)); render(); };
  $("#f-clear").onclick = () => { all.forEach((m) => (m.rm = false)); render(); };

  function setKeeper(g, keeper) {
    g.members.forEach((m) => { m.keep = m === keeper; if (m.keep) m.rm = false; });
  }
  $("#k-apply").onclick = () => {
    const rule = $("#k-rule").value, pref = $("#k-fmt").value;
    const score = {
      life: (m) => [life(m), quality(m)], quality: (m) => [quality(m), life(m)], plays: (m) => [m.plays, life(m)],
      old: (m) => [-Number(added(m).replace(/\D/g, "").slice(0, 8) || 0), life(m)],
      new: (m) => [Number(added(m).replace(/\D/g, "").slice(0, 8) || 0), life(m)], small: (m) => [-m.size, life(m)],
    }[rule];
    const key = (m) => [m.exists ? 1 : 0, pref && m.filetype === pref ? 1 : 0, ...score(m)];
    const cmp = (a, b) => { const ka = key(a), kb = key(b); for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return kb[i] - ka[i]; return 0; };
    groups.forEach((g) => setKeeper(g, [...g.members].sort(cmp)[0]));
    render(); updateCount();
    toast("Version gardée mise à jour dans tous les groupes", "ok");
  };

  // ---------------- affichage
  function summary() {
    let n = 0, bytes = 0;
    for (const g of groups) {
      const k = g.members.find((m) => m.keep);
      for (const m of g.members) if (m.rm) { n++; if (m.exists && m.path !== k.path) bytes += m.size; }
    }
    const free = all.filter((m) => !m.keep && m.disposable).length;
    $("#sum").innerHTML = `<b>${pl(groups.length, "groupe")}</b> · ${free} sans vécu · <b>${pl(n, "version cochée", "versions cochées")}</b> · ${size(bytes)} à libérer`;
    $("#del").disabled = !n;
  }
  function render() {
    const show = $("#show").value;
    list.innerHTML = "";
    for (const [gi, g] of groups.entries()) {
      if (show === "safe" && !g.safe) continue;
      if (show === "checked" && !g.members.some((m) => m.rm)) continue;
      const el = h(`<div class="group" data-g="${gi}"><div class="group-head"><span class="name">${esc(g.label)}</span>
        ${g.safe ? `<span class="badge ok">sans risque</span>` : `<span class="badge warn">à vérifier</span>`}
        <span class="badge">${g.members.length} versions</span><span class="badge">${size(g.freed)} récupérables</span></div>
        <table><tbody>${g.members.map((m, mi) => `<tr class="${m.keep ? "keep-row" : "del-row"}">
          <td style="width:70px"><label class="chk" title="Garder cette version"><input type="radio" name="k${gi}" value="${mi}" ${m.keep ? "checked" : ""}> garder</label></td>
          <td style="width:30px"><input type="checkbox" class="rm" data-m="${mi}" title="Supprimer" ${m.keep ? "disabled" : ""} ${m.rm ? "checked" : ""}></td>
          <td style="width:36px">${m.exists ? playBtn(m.id) : ""}</td>
          <td>${trackCell(m)}</td><td>${fmtBadge(m)} <span class="badge">${size(m.size)}</span> <span class="badge">${dur(m.length)}</span></td>
          <td>${lifeBadges(m)}${m.same_file_as_keeper ? `<span class="badge blue">même fichier</span>` : ""}${!m.keep && m.disposable ? `<span class="badge ok">sans vécu</span>` : ""}</td>
          <td class="path" title="${esc(m.path)}">${esc(m.path)}</td></tr>`).join("")}</tbody></table></div>`);
      el.addEventListener("change", (e) => {
        if (e.target.type === "radio") { setKeeper(g, g.members[Number(e.target.value)]); render(); return; }
        if (e.target.classList.contains("rm")) { g.members[e.target.dataset.m].rm = e.target.checked; summary(); }
      });
      list.append(el);
    }
    summary();
  }
  $("#show").onchange = render;
  $("#quick").onclick = () => {
    const ms = all.filter((m) => !m.keep && m.disposable);
    if (!ms.length) return toast("Aucune version sans vécu : toutes les versions en trop ont au moins une lecture, un cue ou une playlist. Utilise les filtres au-dessus.");
    ms.forEach((m) => (m.rm = true)); render();
    toast(`${pl(ms.length, "version sans vécu cochée", "versions sans vécu cochées")}`, "ok");
  };
  render(); updateCount();

  $("#del").onclick = async () => {
    const decisions = [];
    let n = 0, bytes = 0, withLife = 0;
    for (const g of groups) {
      const keeper = g.members.find((m) => m.keep);
      const remove = g.members.filter((m) => m.rm && !m.keep);
      if (!remove.length) continue;
      decisions.push({ keeper: keeper.id, remove: remove.map((m) => m.id) });
      n += remove.length;
      withLife += remove.filter((m) => !m.disposable).length;
      bytes += remove.filter((m) => m.exists && m.path !== keeper.path).reduce((a, m) => a + m.size, 0);
    }
    if (!n) return toast("Coche les versions à supprimer");
    const merge = $("#merge").checked;
    if (!(await confirmBox(`Supprimer <b>${pl(n, "morceau")}</b> de la collection et envoyer leurs fichiers à la corbeille (≈ <b>${size(bytes)}</b>) ?<br><br>
      ${withLife ? `⚠️ ${pl(withLife, "version a", "versions ont")} des lectures, des cues ou des playlists.<br>` : ""}
      ${merge ? "Les versions gardées récupèrent playlists, historique, compteur de lectures, My Tags et cues manquants." : "<b>Sans fusion</b> : les playlists des versions supprimées perdent ces morceaux."}<br>La base est sauvegardée avant.`, "Supprimer"))) return;
    const r = await POST("/api/duplicates/resolve", { decisions, merge, trash: true });
    toast(`${pl(r.removed, "morceau supprimé", "morceaux supprimés")}, ${size(r.freed)} libérés`, "ok");
    r.errors.forEach((e) => toast(e, "err"));
    route();
  };
};

// ------------------------------------------------------------------ SMASH or PASS
VIEWS.smash = async () => {
  header("SMASH or PASS", "Écoute tes morceaux un par un et décide : <span class='kbd'>→</span> SMASH (je garde), <span class='kbd'>←</span> PASS (je jette). Tu peux aussi glisser la carte à la souris. La session est enregistrée : tu peux arrêter et reprendre plus tard.");
  const root = h(`<div></div>`); view.append(root);
  let st = await GET("/api/smash/state");

  async function setup() {
    const sources = await GET("/api/smash/sources");
    root.innerHTML = `<div class="card"><div class="row"><b>Morceaux à trier :</b>
      <select id="src">${sources.map((s) => `<option value="${esc(s.id)}">${esc(s.name)} (${s.count})</option>`).join("")}</select>
      <label class="chk"><input type="checkbox" id="shuf" checked> Ordre aléatoire</label>
      <button class="btn" id="go">C'est parti</button></div>
      <p class="muted">Astuce : commence par « Jamais joués » ou « Pas joués depuis 1 an ».</p></div>`;
    $("#src").value = sources.find((s) => s.id === "rule:never_played") ? "rule:never_played" : "all";
    $("#go").onclick = async () => { st = await POST("/api/smash/start", { source: $("#src").value, shuffle: $("#shuf").checked }); play(); };
  }

  async function finishScreen() {
    player.pause();
    const r = await GET("/api/smash/results");
    root.innerHTML = `<div class="card"><h2 style="margin-top:0">Résultat : ${r.smash.length} SMASH · ${r.pass.length} PASS</h2>
      <p class="muted">Les SMASH vont dans la playlist <b>RBTools / SMASH</b>. Pour les PASS, tu peux les mettre dans une playlist pour les revoir dans Rekordbox, ou les supprimer directement (corbeille).</p>
      <div class="row"><button class="btn ok" id="f-pl">Créer les playlists SMASH et PASS</button>
      <button class="btn danger" id="f-del" ${r.pass.length ? "" : "disabled"}>Supprimer les ${r.pass.length} PASS (${size(r.pass.reduce((a, t) => a + t.size, 0))})</button>
      <button class="btn ghost" id="f-back">Continuer à trier</button></div></div><h2>PASS</h2><div id="f-list"></div>`;
    $("#f-list").append(trackTable(r.pass, [{ h: "", f: (t) => playBtn(t.id) }, { h: "Morceau", f: trackCell }, { h: "", f: lifeBadges }, { h: "Taille", f: (t) => size(t.size) }], { selectable: false }));
    $("#f-back").onclick = () => play();
    $("#f-pl").onclick = async () => { const x = await POST("/api/smash/finish", { make_playlists: true, trash_pass: false }); toast(`Playlists créées (${x.smash} SMASH, ${x.pass} PASS)`, "ok"); route(); };
    $("#f-del").onclick = async () => {
      if (!(await confirmBox(`Supprimer les <b>${r.pass.length}</b> PASS de la collection et envoyer les fichiers à la corbeille ?`, "Supprimer"))) return;
      const x = await POST("/api/smash/finish", { make_playlists: true, trash_pass: true });
      toast(`${pl(x.removed, "morceau supprimé", "morceaux supprimés")}, ${size(x.freed)} libérés`, "ok"); x.errors.forEach((e) => toast(e, "err")); route();
    };
  }

  function play() {
    if (!st.active) return setup();
    if (st.done || !st.current) return finishScreen();
    const t = st.current, n = st.next;
    const art = (x) => (x.image ? `style="background-image:url('/api/artwork/${encodeURIComponent(x.id)}')"` : "");
    root.innerHTML = `<div class="sp-wrap">
      <div class="row"><span class="badge">${st.index + 1} / ${st.total}</span><span class="badge ok">${st.smash} SMASH</span><span class="badge bad">${st.pass} PASS</span>
        <button class="btn ghost small" id="sp-end">Terminer</button><button class="btn ghost small" id="sp-new">Nouvelle session</button></div>
      <div class="sp-stack">
        ${n ? `<div class="sp-card next"><div class="sp-art" ${art(n)}>${n.image ? "" : "♪"}</div><div class="sp-info"><div class="t">${esc(n.title)}</div><div class="a">${esc(n.artist)}</div></div></div>` : ""}
        <div class="sp-card" id="card"><div class="sp-art" ${art(t)}>${t.image ? "" : "♪"}</div>
          <div class="sp-info"><div class="t" title="${esc(t.title)}">${esc(t.title || t.filename)}</div><div class="a">${esc(t.artist || "—")}</div>
          <div>${t.bpm ? `<span class="badge">${t.bpm} BPM</span>` : ""}${t.key ? `<span class="badge">${esc(t.key)}</span>` : ""}${t.genre ? `<span class="badge">${esc(t.genre)}</span>` : ""}
          ${fmtBadge(t)}<span class="badge">${size(t.size)}</span></div><div style="margin-top:4px">${lifeBadges(t)}</div>
          <div class="muted" style="font-size:12px;margin-top:4px">Ajouté le ${esc(t.added)}</div></div>
          <div class="sp-stamp smash">SMASH</div><div class="sp-stamp pass">PASS</div></div>
      </div>
      <div class="sp-seek"><span id="cur">0:00</span><input type="range" id="seek" min="0" max="1000" value="0"><span>${dur(t.length)}</span></div>
      <div class="sp-buttons">
        <button class="sp-btn small" id="b-undo" title="Annuler (↑)">↶</button>
        <button class="sp-btn pass" id="b-pass" title="PASS (←)">✕</button>
        <button class="sp-btn small" id="b-play" title="Lecture / pause (Espace)">❚❚</button>
        <button class="sp-btn smash" id="b-smash" title="SMASH (→)">♥</button>
        <button class="sp-btn small" id="b-skip" title="Passer sans décider (↓)">⤼</button></div>
      <div class="sp-help"><span class="kbd">←</span> PASS · <span class="kbd">→</span> SMASH · <span class="kbd">↑</span> annuler · <span class="kbd">↓</span> passer ·
        <span class="kbd">Espace</span> pause · <span class="kbd">Maj</span>+<span class="kbd">←</span>/<span class="kbd">→</span> ±15 s · <span class="kbd">1</span>…<span class="kbd">9</span> se placer à 10…90 %</div></div>`;
    player.src = `/api/audio/${encodeURIComponent(t.id)}`;
    player.onloadedmetadata = () => { if (player.duration > 60) player.currentTime = player.duration * 0.3; };
    player.play().catch(() => {});
    player.ontimeupdate = () => { const s = $("#seek"); if (!s || !player.duration) return; s.value = (1000 * player.currentTime) / player.duration; $("#cur").textContent = dur(player.currentTime); };
    $("#seek").oninput = (e) => { if (player.duration) player.currentTime = (e.target.value / 1000) * player.duration; };
    $("#b-play").onclick = toggle;
    $("#b-pass").onclick = () => decide("pass");
    $("#b-smash").onclick = () => decide("smash");
    $("#b-skip").onclick = () => decide("skip");
    $("#b-undo").onclick = undo;
    $("#sp-end").onclick = finishScreen;
    $("#sp-new").onclick = async () => { if (await confirmBox("Abandonner la session en cours (les choix non enregistrés en playlist sont perdus) ?", "Nouvelle session")) { await POST("/api/smash/reset"); st = { active: false }; player.pause(); setup(); } };
    dragify($("#card"));
  }
  function toggle() { if (player.paused) player.play(); else player.pause(); const b = $("#b-play"); if (b) b.textContent = player.paused ? "▶" : "❚❚"; }
  let busy = false;
  async function decide(v) {
    if (busy) return; busy = true;
    const c = $("#card");
    if (c && v !== "skip") { c.style.transform = `translateX(${v === "smash" ? 600 : -600}px) rotate(${v === "smash" ? 25 : -25}deg)`; c.style.opacity = 0; }
    try { st = await POST("/api/smash/decide", { verdict: v }); await new Promise((r) => setTimeout(r, 180)); play(); } finally { busy = false; }
  }
  async function undo() { st = await POST("/api/smash/undo"); play(); }
  function dragify(card) {
    let x0 = null, dx = 0;
    card.onpointerdown = (e) => { x0 = e.clientX; card.setPointerCapture(e.pointerId); card.style.transition = "none"; };
    card.onpointermove = (e) => {
      if (x0 === null) return; dx = e.clientX - x0;
      card.style.transform = `translateX(${dx}px) rotate(${dx / 18}deg)`;
      $(".sp-stamp.smash", card).style.opacity = Math.max(0, dx / 120);
      $(".sp-stamp.pass", card).style.opacity = Math.max(0, -dx / 120);
    };
    card.onpointerup = () => {
      card.style.transition = ""; x0 = null;
      if (dx > 110) decide("smash"); else if (dx < -110) decide("pass");
      else { card.style.transform = ""; $$(".sp-stamp", card).forEach((s) => (s.style.opacity = 0)); }
      dx = 0;
    };
  }
  document.onkeydown = (e) => {
    if (!$("#card") || e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
    if (e.shiftKey && e.key === "ArrowRight") { player.currentTime += 15; e.preventDefault(); return; }
    if (e.shiftKey && e.key === "ArrowLeft") { player.currentTime -= 15; e.preventDefault(); return; }
    const k = { ArrowLeft: () => decide("pass"), ArrowRight: () => decide("smash"), ArrowDown: () => decide("skip"), ArrowUp: undo, " ": toggle }[e.key];
    if (k) { e.preventDefault(); k(); return; }
    if (/^[1-9]$/.test(e.key) && player.duration) player.currentTime = (player.duration * Number(e.key)) / 10;
  };
  play();
};

// ------------------------------------------------------------------ Conversion
VIEWS.convert = async () => {
  header("Conversion en MP3 320 kbps", "Convertit les WAV / FLAC / AIFF en MP3 320 kbps CBR (LAME, tags ID3v2.3, pochette conservée), le format le plus sûr sur toutes les platines. Le morceau garde sa place dans Rekordbox : cues, playlists, historique et analyse sont conservés. Seul le fichier change.");
  const rows = await GET("/api/convert/candidates");
  const total = rows.reduce((a, t) => a + t.size, 0), est = rows.reduce((a, t) => a + t.estimated_mp3, 0);
  view.append(h(`<div class="cards"><div class="stat"><div class="v">${rows.length}</div><div class="l">fichiers lossless</div></div>
    <div class="stat"><div class="v">${size(total)}</div><div class="l">aujourd'hui</div></div>
    <div class="stat"><div class="v">≈ ${size(Math.max(0, total - est))}</div><div class="l">récupérables</div></div></div>`));
  const bar = h(`<div class="toolbar row spread"><label class="chk"><input type="checkbox" id="trash" ${STATUS.settings?.convert_trash_original ? "checked" : ""}> Envoyer les originaux à la corbeille</label>
    <button class="btn" id="go">Convertir la sélection</button></div>`);
  const jobBox = h(`<div></div>`);
  const table = trackTable(rows, [
    { h: "", f: (t) => playBtn(t.id) }, { h: "Morceau", f: trackCell }, { h: "Format", f: (t) => `${fmtBadge(t)} <span class="badge">${t.samplerate / 1000} kHz / ${t.bitdepth || "?"} bits</span>` },
    { h: "Taille", f: (t) => size(t.size) }, { h: "MP3", f: (t) => "≈ " + size(t.estimated_mp3) }, { h: "Chemin", cls: "path", f: (t) => esc(t.path) },
  ]);
  view.append(bar, jobBox, table);
  $("#go").onclick = async () => {
    const ids = table.keys(); if (!ids.length) return toast("Coche les fichiers à convertir");
    if (!(await confirmBox(`Convertir <b>${ids.length}</b> fichiers en MP3 320 kbps ?<br><br>Note : sur certains morceaux, les cues posés sur le WAV peuvent être décalés de quelques millisecondes après conversion (comportement normal du MP3). Vérifie tes morceaux importants.`, "Convertir", false))) return;
    const job = await POST("/api/convert", { ids, trash_original: $("#trash").checked });
    const r = await runJob(job, jobBox);
    toast(`${pl(r.converted, "fichier converti")}${r.freed ? `, ${size(r.freed)} libérés` : ""}`, "ok");
    r.errors.forEach((e) => toast(e, "err"));
    route();
  };
};

// ------------------------------------------------------------------ Orphelins
VIEWS.orphans = async () => {
  header("Fichiers orphelins", "Les fichiers audio présents dans tes dossiers de musique mais jamais importés dans Rekordbox : tu peux les supprimer (corbeille) ou les importer.");
  if (!STATUS.settings?.music_folders?.length) { view.append(h(`<div class="empty">Indique d'abord tes dossiers de musique dans <a href="#settings">Réglages</a>.</div>`)); return; }
  const jobBox = h(`<div></div>`); view.append(jobBox);
  const rows = await runJob(await POST("/api/orphans/scan"), jobBox);
  const bar = h(`<div class="toolbar row spread"><span><b>${rows.length}</b> fichiers · ${size(rows.reduce((a, r) => a + r.size, 0))}</span>
    <div class="row"><button class="btn ghost" id="imp">Importer dans Rekordbox</button><button class="btn danger" id="del">Supprimer (corbeille)</button></div></div>`);
  const table = trackTable(rows, [{ h: "Fichier", f: (r) => `<b>${esc(r.filename)}</b>` }, { h: "Taille", f: (r) => size(r.size) },
    { h: "Dossier", cls: "path", f: (r) => esc(r.folder) }], { key: (r) => r.path });
  view.append(bar, table);
  const actBox = h(`<div></div>`);
  bar.after(actBox);
  const lock = (on) => $$("button", bar).forEach((b) => (b.disabled = on));
  $("#del").onclick = async () => {
    const p = table.keys(); if (!p.length) return toast("Coche des fichiers");
    const bytes = table.selected().reduce((a, r) => a + r.size, 0);
    if (!(await confirmBox(`Envoyer <b>${pl(p.length, "fichier")}</b> à la corbeille (${size(bytes)}) ?`, "Supprimer"))) return;
    lock(true);
    try {
      const r = await runJob(await POST("/api/orphans/trash", { paths: p }), actBox);
      toast(`${pl(r.trashed.length, "fichier supprimé", "fichiers supprimés")}, ${size(r.freed)} libérés (vide la corbeille pour récupérer la place)`, "ok");
      if (r.trashed.length < p.length && !r.errors.length) toast(`${p.length - r.trashed.length} fichier(s) ignoré(s) : hors des dossiers de musique, déjà supprimé(s) ou utilisé(s) par Rekordbox`);
      r.errors.slice(0, 5).forEach((e) => toast(e, "err"));
      if (r.errors.length > 5) toast(`… et ${r.errors.length - 5} autres erreurs`, "err");
    } finally { lock(false); }
    route();
  };
  $("#imp").onclick = async () => {
    const p = table.keys(); if (!p.length) return toast("Coche des fichiers");
    lock(true);
    try {
      const r = await runJob(await POST("/api/orphans/import", { paths: p }), actBox);
      toast(`${pl(r.added, "fichier importé", "fichiers importés")} dans la playlist RBTools / Importés. Lance l'analyse dans Rekordbox.`, "ok");
      r.errors.slice(0, 5).forEach((e) => toast(e, "err"));
    } finally { lock(false); }
    route();
  };
};

// ------------------------------------------------------------------ Manquants
VIEWS.missing = async () => {
  header("Fichiers manquants", "Les morceaux affichés avec un « ! » rouge dans Rekordbox : le fichier a été déplacé ou supprimé. RB Tools les cherche dans tes dossiers de musique (même nom de fichier, idéalement même taille) pour les reconnecter.");
  const jobBox = h(`<div></div>`); view.append(jobBox);
  const rows = await runJob(await POST("/api/missing/scan"), jobBox);
  if (!STATUS.settings?.music_folders?.length) view.append(h(`<p class="muted">Ajoute tes dossiers de musique dans <a href="#settings">Réglages</a> pour que RB Tools puisse retrouver les fichiers.</p>`));
  const found = rows.filter((r) => r.candidates.length).length;
  const bar = h(`<div class="toolbar row spread"><span><b>${rows.length}</b> manquants · <b>${found}</b> retrouvés</span>
    <div class="row"><button class="btn" id="relink">Reconnecter la sélection</button><button class="btn danger" id="rm">Retirer de la collection</button></div></div>`);
  const table = trackTable(rows, [{ h: "Morceau", f: trackCell }, { h: "", f: lifeBadges },
    { h: "Ancien chemin", cls: "path", f: (t) => esc(t.path) },
    { h: "Nouveau fichier", f: (t, i) => t.candidates.length ? `<select class="cand" data-id="${esc(t.id)}">${t.candidates.map((c) => `<option value="${esc(c.path)}">${c.same_size ? "✓ " : ""}${esc(c.path)}</option>`).join("")}</select>` : `<span class="muted">introuvable</span>` }]);
  view.append(bar, table);
  $("#relink").onclick = async () => {
    const pairs = table.selected().filter((t) => t.candidates.length).map((t) => ({ id: t.id, path: $(`.cand[data-id="${CSS.escape(t.id)}"]`, table).value }));
    if (!pairs.length) return toast("Coche des morceaux retrouvés");
    const r = await POST("/api/missing/relink", { pairs }); toast(`${r.relinked} morceaux reconnectés`, "ok"); r.errors.forEach((e) => toast(e, "err")); route();
  };
  $("#rm").onclick = async () => {
    const ids = table.keys(); if (!ids.length) return toast("Coche des morceaux");
    if (!(await confirmBox(`Retirer <b>${ids.length}</b> morceaux de la collection Rekordbox (cues et playlists comprises) ?`, "Retirer"))) return;
    const r = await POST("/api/tracks/remove", { ids, trash: false, reason: "Retrait de morceaux manquants" }); toast(`${r.removed} morceaux retirés`, "ok"); route();
  };
};

// ------------------------------------------------------------------ Qualité
VIEWS.quality = async () => {
  header("Qualité audio", "Les fichiers en dessous de 320 kbps, et le détecteur de <b>faux 320 / faux lossless</b> : un MP3 « 320 » qui coupe à 16 kHz vient en réalité d'un 128 kbps.");
  const low = await GET("/api/quality/low");
  view.append(h(`<h2>Débit inférieur à 320 kbps (${low.length})</h2>`));
  const t1 = trackTable(low, [{ h: "", f: (t) => playBtn(t.id) }, { h: "Morceau", f: trackCell }, { h: "Format", f: fmtBadge }, { h: "", f: lifeBadges }]);
  const b1 = h(`<div class="row" style="margin:8px 0"><button class="btn ghost" id="pl-low">Créer la playlist « Basse qualité »</button></div>`);
  view.append(b1, t1);
  $("#pl-low").onclick = async () => { await POST("/api/playlists/save", { name: "Basse qualité (< 320)", ids: low.map((t) => t.id) }); toast("Playlist créée dans RBTools", "ok"); };
  view.append(h(`<h2>Détecteur de faux 320</h2>`));
  const box = h(`<div><p class="muted">Analyse le spectre de chaque MP3 320 / fichier lossless (≈ 0,5 s par morceau).</p><button class="btn" id="scan">Lancer l'analyse</button></div>`);
  view.append(box);
  $("#scan").onclick = async () => {
    const rows = await runJob(await POST("/api/quality/scan", {}), box);
    box.innerHTML = "";
    const t = trackTable(rows, [{ h: "", f: (t) => playBtn(t.id) }, { h: "Morceau", f: trackCell }, { h: "Format", f: fmtBadge },
      { h: "Verdict", f: (t) => `<span class="badge ${t.level}">${esc(t.verdict)}</span>` }, { h: "", f: lifeBadges }]);
    const b = h(`<div class="row" style="margin:8px 0"><button class="btn ghost" id="pl-fake">Créer la playlist « Faux 320 »</button><button class="btn danger" id="del-fake">Supprimer la sélection</button></div>`);
    box.append(h(`<p><b>${rows.length}</b> fichiers suspects</p>`), b, t);
    $("#pl-fake").onclick = async () => { await POST("/api/playlists/save", { name: "Faux 320 (suspects)", ids: rows.map((t) => t.id) }); toast("Playlist créée", "ok"); };
    $("#del-fake").onclick = () => removeSelected(t.keys());
  };
};

async function removeSelected(ids) {
  if (!ids.length) return toast("Coche des morceaux");
  if (!(await confirmBox(`Supprimer <b>${ids.length}</b> morceaux de la collection et envoyer les fichiers à la corbeille ?`, "Supprimer"))) return;
  const r = await POST("/api/tracks/remove", { ids, trash: true });
  toast(`${pl(r.removed, "morceau supprimé", "morceaux supprimés")}, ${size(r.freed)} libérés`, "ok"); route();
}

// ------------------------------------------------------------------ Analyse
VIEWS.analysis = async () => {
  header("Analyse / BPM", "Morceaux non analysés, sans BPM ou sans tonalité, et BPM probablement doublés ou divisés par deux. Crée une playlist pour tout sélectionner dans Rekordbox et lancer « Analyser la piste ».");
  const rows = await GET("/api/analysis");
  const b = h(`<div class="toolbar row spread"><span><b>${rows.length}</b> morceaux</span><button class="btn" id="pl">Créer la playlist « À analyser »</button></div>`);
  const t = trackTable(rows, [{ h: "", f: (t) => playBtn(t.id) }, { h: "Morceau", f: trackCell }, { h: "BPM", f: (t) => t.bpm || "—" }, { h: "Tonalité", f: (t) => esc(t.key || "—") },
    { h: "Problèmes", f: (t) => t.issues.map((i) => `<span class="badge warn">${esc(i)}</span>`).join("") }], { checked: true });
  view.append(b, t);
  $("#pl").onclick = async () => { const ids = t.keys(); await POST("/api/playlists/save", { name: "À analyser", ids }); toast(`Playlist RBTools / À analyser créée (${ids.length})`, "ok"); };
};

// ------------------------------------------------------------------ Tags
VIEWS.tags = async () => {
  header("Nettoyage des tags", "Uniformise titres et artistes : « ft. / Feat » → « feat. », MAJUSCULES ou minuscules → Casse Normale, espaces en trop, et titre / artiste vides remplis depuis le nom du fichier. Tu peux corriger chaque proposition avant d'appliquer.");
  const opts = h(`<div class="toolbar row spread"><div class="row"><label class="chk"><input type="checkbox" id="orig"> Retirer « (Original Mix) »</label>
    <label class="chk"><input type="checkbox" id="files"> Écrire aussi dans les fichiers</label></div><button class="btn" id="apply">Appliquer la sélection</button></div>`);
  const box = h(`<div></div>`);
  view.append(opts, box);
  let rows = [], table;
  async function load() {
    rows = await GET(`/api/tags/suggest?remove_original=${$("#orig").checked}`);
    box.innerHTML = "";
    table = trackTable(rows, [
      { h: "Avant", f: (r) => `<div class="t-title">${esc(r.old_title || "(vide)")}</div><div class="t-artist">${esc(r.old_artist || "(vide)")}</div>` },
      { h: "Après", f: (r) => `<input type="text" class="wide nt" data-id="${esc(r.id)}" value="${esc(r.title)}"><input type="text" class="wide na" data-id="${esc(r.id)}" value="${esc(r.artist)}" style="margin-top:3px">` },
      { h: "Pourquoi", f: (r) => r.reasons.map((x) => `<span class="badge">${esc(x)}</span>`).join("") }], { checked: true });
    box.append(h(`<p><b>${rows.length}</b> propositions</p>`), table);
  }
  $("#orig").onchange = load;
  $("#apply").onclick = async () => {
    const changes = table.selected().map((r) => ({ id: r.id, title: $(`.nt[data-id="${CSS.escape(r.id)}"]`, box).value, artist: $(`.na[data-id="${CSS.escape(r.id)}"]`, box).value }));
    if (!changes.length) return toast("Rien de sélectionné");
    const r = await POST("/api/tags/apply", { changes, write_files: $("#files").checked });
    toast(`${r.updated} morceaux mis à jour`, "ok"); r.errors.forEach((e) => toast(e, "err")); load();
  };
  await load();
  const art = await GET("/api/tags/artwork");
  const ab = h(`<div class="card" style="margin-top:20px"><div class="row spread"><div><b>Pochettes manquantes : ${art.length}</b><div class="muted">Morceaux sans image dans Rekordbox.</div></div>
    <button class="btn ghost" id="pl-art">Créer la playlist « Sans pochette »</button></div></div>`);
  view.append(ab);
  $("#pl-art").onclick = async () => { await POST("/api/playlists/save", { name: "Sans pochette", ids: art.map((t) => t.id) }); toast("Playlist créée", "ok"); };
};

// ------------------------------------------------------------------ Renommer
VIEWS.rename = async () => {
  header("Renommer / ranger les fichiers", "Renomme les fichiers d'après leurs tags et, si tu veux, range-les dans des dossiers. Les chemins sont mis à jour dans Rekordbox : rien ne casse (cues, playlists et analyse sont conservés).");
  const pat = STATUS.settings?.rename_pattern || "{artist} - {title}";
  const form = h(`<div class="card"><div class="grid2">
    <div><b>Nom du fichier</b><br><input type="text" class="wide" id="pat" value="${esc(pat)}"></div>
    <div><b>Sous-dossiers (optionnel)</b><br><input type="text" class="wide" id="fpat" placeholder="{genre}/{year}"></div></div>
    <div style="margin-top:10px"><b>Dossier de destination (si sous-dossiers)</b><br><input type="text" class="wide" id="root" placeholder="${esc(STATUS.settings?.music_folders?.[0] || "D:/Musique")}"></div>
    <p class="muted">Champs : {artist} {title} {album} {genre} {label} {year} {bpm} {key} {remixer}</p>
    <button class="btn" id="prev">Prévisualiser</button></div>`);
  const box = h(`<div></div>`);
  view.append(form, box);
  $("#prev").onclick = async () => {
    const rows = await POST("/api/rename/preview", { pattern: $("#pat").value, folder_pattern: $("#fpat").value, root: $("#root").value });
    box.innerHTML = "";
    const t = trackTable(rows, [{ h: "Avant", cls: "path", f: (r) => esc(r.old) }, { h: "Après", f: (r) => `${esc(r.new)}${r.conflict ? ' <span class="badge warn">nom déjà pris : (2) ajouté</span>' : ""}` }], { checked: true });
    const b = h(`<div class="toolbar row spread"><span><b>${rows.length}</b> fichiers à renommer</span><button class="btn" id="ap">Renommer la sélection</button></div>`);
    box.append(b, t);
    $("#ap").onclick = async () => {
      const moves = t.selected(); if (!moves.length) return;
      if (!(await confirmBox(`Renommer / déplacer <b>${moves.length}</b> fichiers ?`, "Renommer", false))) return;
      const r = await POST("/api/rename/apply", { moves }); toast(`${r.renamed} fichiers renommés`, "ok"); r.errors.forEach((e) => toast(e, "err")); $("#prev").click();
    };
  };
};

// ------------------------------------------------------------------ Playlists
VIEWS.playlists = async () => {
  header("Playlists", "Génère des playlists « hygiène » (dans le dossier RBTools de Rekordbox) pour trier ta collection, et nettoie les playlists vides ou les morceaux en double dans une même playlist.");
  const rules = await GET("/api/hygiene");
  const c1 = h(`<div class="card"><b>Playlists automatiques</b><div style="margin:10px 0">${rules.map((r) => `<label class="chk" style="display:flex;margin:4px 0"><input type="checkbox" value="${r.rule}"> ${esc(r.name)} <span class="badge">${r.count}</span></label>`).join("")}</div>
    <button class="btn" id="gen">Créer / mettre à jour</button> <span class="muted">Les playlists existantes du même nom dans RBTools sont remplacées.</span></div>`);
  view.append(c1);
  $("#gen").onclick = async () => {
    const sel = $$("input:checked", c1).map((c) => c.value); if (!sel.length) return toast("Choisis au moins une playlist");
    const r = await POST("/api/hygiene/generate", { rules: sel }); toast(`Créées : ${Object.entries(r.created).map(([k, v]) => `${k} (${v})`).join(", ")}`, "ok");
  };
  const p = await GET("/api/playlists/problems");
  const c2 = h(`<div class="card"><b>Nettoyage</b><div style="margin:10px 0">
    ${p.empty.map((x) => `<label class="chk" style="display:flex"><input type="checkbox" class="d" value="${esc(x.id)}" checked> Playlist vide : ${esc(x.name)}</label>`).join("")}
    ${p.empty_folders.map((x) => `<label class="chk" style="display:flex"><input type="checkbox" class="d" value="${esc(x.id)}" checked> Dossier vide : ${esc(x.name)}</label>`).join("")}
    ${p.duplicate_entries.map((x) => `<label class="chk" style="display:flex"><input type="checkbox" class="dd" value="${esc(x.id)}" checked> ${esc(x.name)} : ${x.duplicates} morceau(x) en double (${esc(x.tracks.slice(0, 3).join(", "))}${x.tracks.length > 3 ? "…" : ""})</label>`).join("")}
    ${!p.empty.length && !p.empty_folders.length && !p.duplicate_entries.length ? '<div class="muted">Tout est propre 🎉</div>' : ""}</div>
    <button class="btn" id="fix">Nettoyer la sélection</button></div>`);
  view.append(c2);
  $("#fix").onclick = async () => {
    const del = $$(".d:checked", c2).map((c) => c.value), dd = $$(".dd:checked", c2).map((c) => c.value);
    if (!del.length && !dd.length) return;
    const r = await POST("/api/playlists/fix", { delete: del, dedupe: dd }); toast(`${r.deleted_playlists} playlists supprimées, ${r.removed_entries} doublons retirés`, "ok"); route();
  };
};

// ------------------------------------------------------------------ Stats
function bars(items, fmt = (v) => v) {
  const max = Math.max(1, ...items.map((i) => i[1]));
  return `<div class="bars">${items.map(([k, v]) => `<div class="bar"><span class="lbl" title="${esc(k)}">${esc(k)}</span><div><div class="fill" style="width:${(100 * v) / max}%"></div></div><span class="n">${fmt(v)}</span></div>`).join("")}</div>`;
}
VIEWS.stats = async () => {
  header("Statistiques", "Un aperçu de ta collection.");
  const s = await GET("/api/stats");
  view.append(h(`<div class="cards"><div class="stat"><div class="v">${s.count}</div><div class="l">morceaux</div></div>
    <div class="stat"><div class="v">${size(s.size)}</div><div class="l">au total</div></div><div class="stat"><div class="v">${dur(s.duration)}</div><div class="l">de musique</div></div>
    <div class="stat"><div class="v">${s.count ? Math.round((100 * s.never_played) / s.count) : 0} %</div><div class="l">jamais joués</div></div></div>`));
  view.append(h(`<div class="grid2">
    <div class="card"><b>Espace par format</b>${bars(s.format_size, size)}</div><div class="card"><b>Formats</b>${bars(s.formats)}</div>
    <div class="card"><b>BPM</b>${bars(s.bpm)}</div><div class="card"><b>Tonalités</b>${bars(s.keys)}</div>
    <div class="card"><b>Genres</b>${bars(s.genres)}</div><div class="card"><b>Artistes</b>${bars(s.top_artists)}</div>
    <div class="card"><b>Ajouts par année</b>${bars(s.added_per_year)}</div>
    <div class="card"><b>Les plus joués</b>${bars(s.top_played.map((t) => [`${t.artist} - ${t.title}`, t.plays]))}</div></div>`));
};

// ------------------------------------------------------------------ USB
VIEWS.usb = async () => {
  header("Clé USB / bibliothèque", "Compare une clé exportée par Rekordbox avec ta bibliothèque : ce qui est sur la clé mais plus dans la collection, et ce qui manque sur la clé.");
  const pls = await GET("/api/playlists");
  const f = h(`<div class="card row"><input type="text" id="p" placeholder="${navigator.platform.startsWith("Win") ? "E:\\" : "/Volumes/MA_CLE"}" style="flex:1">
    <select id="pl"><option value="">Toute la collection</option>${pls.filter((p) => p.attribute === 0).map((p) => `<option value="${esc(p.id)}">${esc(p.name)} (${p.count})</option>`).join("")}</select>
    <button class="btn" id="go">Comparer</button></div>`);
  const box = h(`<div></div>`); view.append(f, box);
  $("#go").onclick = async () => {
    const r = await POST("/api/usb", { path: $("#p").value, playlist_id: $("#pl").value });
    box.innerHTML = `<p>${r.usb_count} fichiers sur la clé · ${r.lib_count} morceaux comparés</p><h2>Sur la clé mais pas dans la bibliothèque (${r.only_usb.length})</h2>`;
    box.append(trackTable(r.only_usb, [{ h: "Fichier", f: (x) => esc(x.filename) }, { h: "Taille", f: (x) => size(x.size) }, { h: "Chemin", cls: "path", f: (x) => esc(x.path) }], { selectable: false }));
    box.append(h(`<h2>Dans la bibliothèque mais pas sur la clé (${r.only_library.length})</h2>`));
    const t = trackTable(r.only_library, [{ h: "Morceau", f: trackCell }, { h: "Fichier", cls: "path", f: (x) => esc(x.filename) }], { checked: true });
    const b = h(`<div class="row" style="margin:8px 0"><button class="btn ghost">Créer la playlist « À exporter »</button></div>`);
    b.firstChild.onclick = async () => { await POST("/api/playlists/save", { name: "À exporter", ids: t.keys() }); toast("Playlist créée : exporte-la sur ta clé depuis Rekordbox", "ok"); };
    box.append(b, t);
  };
};

// ------------------------------------------------------------------ Wishlist
VIEWS.wishlist = async () => {
  header("Wishlist", "Colle une liste de morceaux (une ligne « Artiste - Titre » par morceau, ou un CSV exporté de Spotify / Beatport / Exportify) pour voir ce que tu as déjà et ce qu'il te manque.");
  const f = h(`<div class="card"><textarea id="txt" placeholder="Artiste - Titre&#10;Artiste - Titre (Extended Mix)"></textarea><div class="row" style="margin-top:8px"><button class="btn" id="go">Comparer</button></div></div>`);
  const box = h(`<div></div>`); view.append(f, box);
  $("#go").onclick = async () => {
    const r = await POST("/api/wishlist", { text: $("#txt").value });
    const miss = r.filter((x) => !x.found), got = r.filter((x) => x.found);
    box.innerHTML = `<div class="cards"><div class="stat"><div class="v">${got.length}</div><div class="l">déjà dans ta bibliothèque</div></div><div class="stat"><div class="v">${miss.length}</div><div class="l">manquants</div></div></div>
      <div class="row"><button class="btn ghost" id="copy">Copier la liste des manquants</button><button class="btn ghost" id="pl">Playlist des morceaux trouvés</button></div>
      <h2>Manquants</h2>`;
    box.append(trackTable(miss, [{ h: "Artiste", f: (x) => esc(x.artist) }, { h: "Titre", f: (x) => esc(x.title) },
      { h: "", f: (x) => `<a class="badge blue" target="_blank" rel="noopener" href="https://www.beatport.com/search?q=${encodeURIComponent(x.artist + " " + x.title)}">Beatport</a> <a class="badge blue" target="_blank" rel="noopener" href="https://bandcamp.com/search?q=${encodeURIComponent(x.artist + " " + x.title)}">Bandcamp</a>` }], { selectable: false }));
    box.append(h(`<h2>Trouvés</h2>`));
    box.append(trackTable(got, [{ h: "Recherché", f: (x) => `${esc(x.artist)} - ${esc(x.title)}` }, { h: "Dans ta bibliothèque", f: (x) => `${esc(x.match.artist)} - ${esc(x.match.title)}` },
      { h: "", f: (x) => (x.score < 1 ? `<span class="badge warn">ressemblant (${Math.round(x.score * 100)} %)</span>` : `<span class="badge ok">exact</span>`) }], { selectable: false }));
    $("#copy").onclick = () => { navigator.clipboard.writeText(miss.map((x) => (x.artist ? `${x.artist} - ${x.title}` : x.title)).join("\n")); toast("Copié", "ok"); };
    $("#pl").onclick = async () => { await POST("/api/playlists/save", { name: "Wishlist (trouvés)", ids: got.map((x) => x.match.id) }); toast("Playlist créée", "ok"); };
  };
};

// ------------------------------------------------------------------ Réglages
VIEWS.settings = async () => {
  await refreshStatus();
  const s = STATUS.settings || {};
  header("Réglages", "");
  const f = h(`<div class="card">
    <p><b>Base Rekordbox (master.db)</b><br><span class="muted">Laisse vide pour la détection automatique (Rekordbox 7 puis 6). Actuelle : ${esc(STATUS.db_path || "aucune")}</span><br>
      <input type="text" class="wide" id="db" value="${esc(s.db_path)}" placeholder="${navigator.platform.startsWith("Win") ? "C:\\Users\\moi\\AppData\\Roaming\\Pioneer\\rekordbox\\master.db" : "/Users/moi/Library/Pioneer/rekordbox/master.db"}"></p>
    <p><b>Dossiers de musique</b> <span class="muted">(un par ligne : utilisés pour les fichiers orphelins et la recherche des fichiers manquants)</span><br>
      <textarea id="mf" style="min-height:90px">${esc((s.music_folders || []).join("\n"))}</textarea></p>
    <p><b>Nombre de sauvegardes conservées</b> <span class="muted">(chaque sauvegarde ≈ ${size(STATUS.db_size)})</span><br><input type="number" id="keep" min="1" max="50" value="${s.backup_keep}"></p>
    <p><label class="chk"><input type="checkbox" id="cto" ${s.convert_trash_original ? "checked" : ""}> Conversion MP3 : envoyer l'original à la corbeille</label></p>
    <p><b>Modèle de nom de fichier</b><br><input type="text" class="wide" id="rp" value="${esc(s.rename_pattern)}"></p>
    <button class="btn" id="save">Enregistrer</button></div>`);
  view.append(f);
  $("#save").onclick = async () => {
    await POST("/api/settings", { db_path: $("#db").value.trim(), music_folders: $("#mf").value.split("\n").map((x) => x.trim()).filter(Boolean),
      backup_keep: Number($("#keep").value) || 3, convert_trash_original: $("#cto").checked, rename_pattern: $("#rp").value });
    toast("Réglages enregistrés", "ok"); refreshStatus();
  };
};

// ------------------------------------------------------------------ démarrage
buildNav();
refreshStatus().then(route);
