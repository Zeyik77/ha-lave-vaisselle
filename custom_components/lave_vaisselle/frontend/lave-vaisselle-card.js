/* Carte Lave-vaisselle, servie par l'intégration lave_vaisselle. */
const VERSION = "1.1.0";
const DOMAIN = "lave_vaisselle";
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

// Bleu en marche ou prêt, vert quand c'est propre, orange en pause, rouge à l'arrêt forcé, gris éteint.
const [BLUE, GREEN, ORANGE, RED, GREY] = ["#2196f3", "#43a047", "#ff9800", "#f44336", "#78909c"];
const TINTS = { lavage: BLUE, pret: BLUE, differe: BLUE, termine: GREEN, pause: ORANGE, probleme: RED, arret: GREY, indisponible: GREY };
const BUSY = ["lavage", "pause", "probleme", "differe"];

const lasting = (ms) => {
  const n = Math.max(1, Math.round(ms / 6e4));
  return n < 60 ? `${n} min` : `${Math.floor(n / 60)} h${n % 60 ? ` ${String(n % 60).padStart(2, "0")}` : ""}`;
};
const clock = (iso) => { const d = new Date(iso); return `${d.getHours()} h ${String(d.getMinutes()).padStart(2, "0")}`; };
const day = (iso) => {
  const d = new Date(iso); const t = new Date();
  const n = Math.round((new Date(t.getFullYear(), t.getMonth(), t.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 864e5);
  return n === 0 ? "Aujourd'hui" : n === 1 ? "Hier" : d.toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
};
const plural = (n, word) => `${n} ${word}${n > 1 ? "s" : ""}`;

/* ---------- dessins ---------- */
const line = (d) => `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
const CLOSE = line('<path d="M6 6l12 12M18 6 6 18"/>');
// Un dessin par famille de programmes, reconnue à sa clé.
const KINDS = [
  [/machine_care/, '<path d="M14.500 6.500a4 4 0 0 0-5.300 5.100L4 16.800 7.200 20l5.200-5.200a4 4 0 0 0 5.100-5.300L15 12l-3-3z"/>'],
  [/pre_rinse/, '<path d="M8 4c2 2.600 3 4.200 3 5.700a3 3 0 0 1-6 0C5 8.200 6 6.600 8 4zM16 11c2 2.600 3 4.200 3 5.700a3 3 0 0 1-6 0c0-1.500 1-3.100 3-5.700z"/>'],
  [/night|silence/, '<path d="M19 14.500A7.500 7.500 0 1 1 10 5a6 6 0 0 0 9 9.500z"/>'],
  [/eco|efficient/, '<path d="M5 19c0-9 5-14 14-14 0 9-4 13-9 13-2 0-3.500-1-4-2.500M5 19c2-5 5-7.500 9-9"/>'],
  [/glas/, '<path d="M7 4h10l-.7 6a4.300 4.300 0 0 1-8.600 0zM12 14.500V20M8.500 20h7"/>'],
  [/quick|kurz|express|super/, '<circle cx="12" cy="13" r="7"/><path d="M12 9v4l2.500 2M10 3h4"/>'],
  [/auto|learning|magic/, '<path d="M11 4l1.700 5.300L18 11l-5.300 1.700L11 18l-1.700-5.300L4 11l5.300-1.700zM18.500 15.500v5M16 18h5"/>'],
  [/./, '<path d="M5 11h14v5a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3zM3 11h18M9 4c-1 1.300 1 2.200 0 3.500M14 4c-1 1.300 1 2.200 0 3.500"/>'],
].map(([test, d]) => [test, line(d)]);
const kind = (program) => KINDS.find(([test]) => test.test(program))[1];
const CHART = line('<path d="M4 20h16M7 16v-4M12 16V6M17 16v-7"/>');
const CHEVRON = line('<path d="m6 9 6 6 6-6"/>').replace("<svg", '<svg class="chev"');
const TOOTH = "M10.6 2h2.8l.5 2.6 1.9.8 2.2-1.5 2 2-1.5 2.2.8 1.9 2.7.5v2.8l-2.7.5-.8 1.9 1.5 2.2-2 2-2.2-1.5-1.9.8-.5 2.8h-2.8l-.5-2.7-1.9-.8-2.2 1.5-2-2 1.5-2.2-.8-1.9L2 13.4v-2.8l2.7-.5.8-1.9L4 6l2-2 2.2 1.5 1.9-.8z";
const GEAR = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${TOOTH}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><circle cx="12" cy="12" r="3.2" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>`;

// Emblème de 120 x 64 : l'appareil, entouré de l'avancement du lavage.
const [CX, CY, R] = [73, 32, 23];
const at = (deg) => `${(CX + R * Math.sin(deg * Math.PI / 180)).toFixed(2)} ${(CY - R * Math.cos(deg * Math.PI / 180)).toFixed(2)}`;
const DROP = (x, y) => `<path class="drop" d="M${x} ${y}c1.6 2 2.2 3 2.200 4a2.200 2.200 0 0 1-4.400 0c0-1 .6-2 2.200-4z"/>`;
const INSIDE = {
  wash: DROP(-4, -3) + DROP(0, 0) + DROP(4, -3),
  clean: '<path class="ink" d="m-4.500 3 3 3.200 6-7"/>',
  pause: '<path class="ink" d="M-2.500-.5v7M2.500-.5v7"/>',
  stop: '<path class="ink" d="M0-1.500v5M0 7v.01"/>',
  idle: '<path class="ink" d="M-5 6.500h10M-3.500 6.500V1M0 6.500V-1M3.500 6.500V1"/>',
};
const LOOK = { lavage: "wash", termine: "clean", pause: "pause", probleme: "stop" };
function scene(stage, share) {
  const ring = Array.from({ length: 30 }, (_, i) => `<path class="seg${i < Math.round(share * 30) ? " on" : ""}" d="M${at(i * 12 + 2)}A${R} ${R} 0 0 1 ${at(i * 12 + 10)}"/>`).join("");
  return `<g class="${stage}"><circle class="halo" cx="${CX}" cy="${CY}" r="30"/><circle class="halo far" cx="${CX}" cy="${CY}" r="41"/>${ring}<g transform="translate(${CX} ${CY})"><rect class="box" x="-11" y="-13" width="22" height="26" rx="2.500"/><path class="ink" d="M-11-6.500h22M-7-9.800h4M6.500-9.800v.01"/>${INSIDE[LOOK[stage] ?? "idle"]}</g></g>`;
}

const CSS = `
:host{display:block;--moon:#f2b632;
--line:var(--divider-color,#8883);--soft:color-mix(in srgb,var(--primary-text-color,#222) 7%,transparent);--ink:var(--primary-text-color,#222);--mut:var(--secondary-text-color,#666);--card:var(--card-background-color,#fff);--tint:#2196f3}
*{box-sizing:border-box}ha-card{--accent:var(--tint);overflow:hidden;color:var(--ink);font-size:14px;line-height:1.4}
button{font:inherit;color:inherit;cursor:pointer;border:0;background:none;padding:0}
:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.hero{--pale:color-mix(in srgb,var(--tint) 62%,var(--ink));position:relative;display:flex;align-items:center;min-height:64px;padding:8px 112px 8px 16px;overflow:hidden;background:radial-gradient(circle at calc(100% - 47px) 50%,color-mix(in srgb,var(--tint) 50%,var(--card)),color-mix(in srgb,var(--tint) 15%,var(--card)) 75%)}
.hero svg{position:absolute;right:0;top:50%;width:120px;height:64px;margin-top:-32px;overflow:visible}.head{min-width:0}
.big{font-size:18px;line-height:1.25;font-weight:600;overflow-wrap:break-word}.sub{font-size:13px;color:color-mix(in srgb,var(--ink) 80%,transparent);overflow-wrap:anywhere}
.bar{height:4px;background:var(--tint)}
.halo{fill:none;stroke:var(--ink);stroke-opacity:.12}.far{stroke-opacity:.07}.seg{fill:none;stroke:var(--pale);stroke-width:3;stroke-opacity:.2}.seg.on{stroke-opacity:1}
.box{fill:var(--tint);stroke:var(--pale);stroke-width:1.3}.ink{fill:none;stroke:#fff;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}.drop{fill:#fff}
.body{padding:14px 16px 16px;display:grid;gap:14px}
.ghost,.go{min-height:48px;padding:6px 14px;border-radius:12px;background:var(--soft)}.go{background:#1976d2;color:#fff;font-weight:600}.stop{background:color-mix(in srgb,#f44336 18%,transparent)}.stop.sure{background:#d32f2f;color:#fff;font-weight:600}button:disabled{opacity:.5;cursor:default}.duo{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:8px}
.warn{border-radius:12px;padding:10px 12px;background:color-mix(in srgb,var(--moon) 20%,transparent);display:grid;gap:4px}
.pick{display:flex;align-items:center;gap:12px;width:100%;min-height:60px;padding:8px 14px;border-radius:12px;background:var(--soft);text-align:left}.pick svg,.tile svg{width:24px;height:24px;flex:none;color:var(--mut)}.pick span{flex:1;min-width:0;font-size:16px;font-weight:600;overflow-wrap:anywhere}.pick small{display:block;font-size:13px;font-weight:400;color:var(--mut)}
.tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}.tile{display:grid;justify-items:center;align-content:center;gap:6px;min-height:84px;padding:10px 4px;border-radius:12px;background:var(--soft);font-size:13px;line-height:1.25;text-align:center;overflow-wrap:anywhere}.tile[aria-pressed=true]{background:color-mix(in srgb,#2196f3 24%,transparent);box-shadow:inset 0 0 0 2px #2196f3;font-weight:600}.tile[aria-pressed=true] svg{color:color-mix(in srgb,#2196f3 70%,var(--ink))}
.chips{display:flex;flex-wrap:wrap;gap:8px}.chip{min-height:44px;padding:6px 16px;border-radius:22px;background:var(--soft)}.chip[aria-pressed=true]{background:color-mix(in srgb,#2196f3 24%,transparent);box-shadow:inset 0 0 0 2px #2196f3;font-weight:600}
.foot{display:flex;align-items:center;min-height:44px}.foot .sum{flex:1;min-width:0}.foot>span{flex:1;color:var(--mut)}.foot h3{flex:1;margin:0;font-size:16px;font-weight:600}.gear{flex:none;width:44px;height:44px;margin-right:-10px;display:grid;place-items:center;color:var(--mut)}.gear svg{width:22px;height:22px}
.ops{display:grid;gap:8px;border-top:1px solid var(--line);padding-top:6px;margin-bottom:-6px}.note{color:var(--mut);font-size:13px;margin:0}.ops:first-child{border-top:0;padding-top:0}
.sum{display:flex;align-items:center;gap:12px;width:100%;min-height:44px;text-align:left}.sum b{flex:1;font-weight:600}.sum svg{width:22px;height:22px;flex:none;color:var(--mut)}[aria-expanded=true]>.chev{transform:rotate(180deg)}
.incs{list-style:none;margin:0;padding:0}.incs li{display:flex;align-items:center;gap:12px;min-height:44px}.incs div{flex:1;min-width:0}.incs p{margin:0;font-size:13px;color:var(--mut)}.incs b{font-weight:600;font-variant-numeric:tabular-nums}
.set{display:grid;gap:8px}.set+.set{border-top:1px solid var(--line);padding-top:14px}.set h3{margin:0;font-size:15px;font-weight:600}
.set>label:not(.tog){display:grid;gap:4px;font-size:13px;color:var(--mut);min-width:0}
.field{-webkit-appearance:none;appearance:none;width:100%;min-width:0;min-height:48px;padding:8px 36px 8px 12px;border:0;border-radius:12px;color:var(--ink);font:inherit;font-size:16px;text-overflow:ellipsis;background:var(--soft) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%23888' stroke-width='2' stroke-linecap='round'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E") no-repeat right 10px center/20px}.field option{background:var(--card);color:var(--ink)}.field[type=time]{background-image:none;padding-right:12px;text-align:left}.field::-webkit-calendar-picker-indicator{display:none}.field::-webkit-date-and-time-value{text-align:left}
.count{display:flex;align-items:center;justify-content:center;gap:16px}.count button{width:56px;height:56px;border-radius:16px;background:var(--soft);font-size:26px;line-height:1}.count output{min-width:96px;text-align:center;font-size:44px;line-height:1.1;font-weight:600;font-variant-numeric:tabular-nums}.mid{text-align:center}
.step{display:flex;align-items:center;gap:4px;min-height:48px}.step span{flex:1}.step button{width:44px;height:44px;border-radius:12px;background:var(--soft);font-size:22px;line-height:1}.step output{min-width:72px;text-align:center;font-weight:600;font-variant-numeric:tabular-nums}
.tog{display:flex;align-items:center;gap:12px;min-height:44px;cursor:pointer}.tog span{flex:1;min-width:0;overflow-wrap:anywhere}.tog small{display:block;font-size:12px;color:var(--mut)}
.tog input{-webkit-appearance:none;appearance:none;flex:none;position:relative;width:48px;height:28px;margin:0;border-radius:14px;background:color-mix(in srgb,var(--ink) 22%,transparent);cursor:pointer;transition:background .2s}.tog input::after{content:"";position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:50%;background:#fff;box-shadow:0 1px 3px #0006;transition:transform .2s}.tog input:checked{background:#2196f3}.tog input:checked::after{transform:translateX(20px)}
@keyframes fall{0%{transform:translateY(-3px);opacity:0}30%{opacity:1}100%{transform:translateY(5px);opacity:0}}
.lavage .drop{animation:fall 1.5s ease-in infinite}.lavage .drop:nth-of-type(2){animation-delay:.5s}.lavage .drop:nth-of-type(3){animation-delay:1s}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
`;

class LaveVaisselleCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._html = {};
    this._wait = {}; // réglages envoyés, pas encore confirmés par Home Assistant
    this._timers = {};
  }

  static getStubConfig() { return {}; }

  static getConfigForm() {
    return { schema: [{ name: "compact", selector: { boolean: {} } }], computeLabel: () => "Version compacte (bannière seule)" };
  }

  setConfig(config) {
    this._config = config; this._html = {};
    if (this._hass) this._render();
  }

  getCardSize() { return this._config?.compact ? 2 : 6; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  connectedCallback() {
    this._tick = setInterval(() => this._render(), 30000);
    if (this._bound) return;
    this._bound = true;
    const root = this.shadowRoot;
    root.addEventListener("click", (e) => this._click(e));
    root.addEventListener("change", (e) => {
      const { key, phone } = e.target.dataset;
      if (e.target.type === "time") { this._time = e.target.value; return; } // envoyé en quittant le champ
      this._hold = false;
      if (phone) {
        const chosen = this._opt("notify");
        this._set("notify", e.target.checked ? [...chosen, phone] : chosen.filter((p) => p !== phone));
      } else if (key) this._set(key, e.target.type === "checkbox" ? e.target.checked : e.target.value);
    });
    // Une heure en cours de saisie se fermerait si la carte se redessinait.
    const field = (e) => e.target.type === "time";
    root.addEventListener("focusin", (e) => { if (field(e)) this._hold = true; });
    root.addEventListener("focusout", (e) => {
      if (!field(e)) return;
      this._hold = false;
      const time = this._time; this._time = null;
      if (time) this._wait.reminder_time = time;
      // Après l'appui qui a fait quitter le champ : redessiner tout de suite le perdrait.
      setTimeout(() => (time ? this._set("reminder_time", time) : this._render()), 300);
    });
  }

  disconnectedCallback() { clearInterval(this._tick); this._hold = false; }

  set hass(hass) {
    const before = this._state;
    this._hass = hass;
    const known = hass.states["sensor.lave_vaisselle_suivi"];
    this._state = known?.attributes.integration === DOMAIN ? known
      : Object.values(hass.states).find((s) => s.entity_id.startsWith("sensor.") && s.attributes.integration === DOMAIN);
    if (before !== this._state || !this._html.head) this._render();
  }

  _toast(message) { this.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail: { message } })); }

  async _call(service, data = {}) {
    try {
      await this._hass.callService(DOMAIN, service, data, undefined, false); // l'erreur est affichée ici
      return true;
    } catch (err) {
      this._toast((err?.message || "Action refusée").replace(/^Validation error: /, ""));
      return false;
    }
  }

  // Affiche le choix tout de suite ; plusieurs appuis rapprochés partent en un seul envoi.
  _set(name, value, delay = 0) {
    this._wait[name] = value;
    this._render();
    clearTimeout(this._timers[name]);
    this._timers[name] = setTimeout(async () => {
      const [program, option] = name.split("/");
      const done = option ? await this._call("set_option", { program, option, value })
        : name === "stock" ? await this._call("set_tablets", { value }) : await this._call("configure", { [name]: value });
      setTimeout(() => {
        if (this._wait[name] !== value) return;
        delete this._wait[name];
        this._html.body = null;
        this._render();
      }, done ? 1000 : 0);
    }, delay);
  }

  _opt(name) { return this._wait[name] ?? this._state.attributes.settings[name]; }
  get _stock() { return this._wait.stock ?? this._state.attributes.stock; }

  async _command(service) {
    if (this._busy) return;
    this._open = false;
    this._busy = service;
    this._render();
    await this._call(service);
    this._busy = null;
    this._render();
  }

  async _click(e) {
    const b = e.target.closest("[data-do]");
    if (!b) return;
    const { do: act, arg } = b.dataset;
    if (act === "tab") this._tab = this._tab === arg ? null : arg;
    else if (act === "all") this._all = !this._all;
    else if (act === "open") this._open = !this._open;
    else if (act === "program") { this._open = false; return this._set("program", arg); }
    else if (act === "option") {
      const program = this._program(this._state.attributes);
      return this._set(`${program}/${arg}`, b.getAttribute("aria-pressed") !== "true");
    }
    else if (act === "command") return this._command(arg);
    else if (act === "stop") {
      clearTimeout(this._undo);
      if (this._sure) { this._sure = false; return this._command("stop"); }
      this._sure = true;
      this._undo = setTimeout(() => { this._sure = false; this._render(); }, 5000);
    } else if (act === "count") return this._set("stock", Math.min(999, Math.max(0, this._stock + Number(arg))), 700);
    else if (act === "pack") return this._set("stock", Math.min(999, this._stock + this._opt("pack")));
    else if (act === "care") { if (await this._call("enable_care")) this._toast("Capteurs activés, ils arrivent dans une minute"); }
    else if (act === "test") { if (await this._call("test")) this._toast("Notification d'essai envoyée"); }
    else if (act === "step") {
      const by = Number(b.dataset.by);
      return this._set(arg, Math.min(arg === "pack" ? 300 : 200, Math.max(arg === "pack" ? 1 : 0, this._opt(arg) + by)), 700);
    }
    this._render();
  }

  _put(id, html) {
    if (this._html[id] === html) return;
    this._html[id] = html;
    this.shadowRoot.getElementById(id).innerHTML = html;
  }

  _render() {
    if (!this._config || !this._hass || this._hold) return;
    const root = this.shadowRoot;
    if (!root.getElementById("body")) {
      root.innerHTML = `<style>${CSS}</style><ha-card><div class="hero"><div class="head" id="head" role="status"></div><svg viewBox="0 0 120 64" aria-hidden="true" id="scene"></svg></div><div class="bar"></div><div id="body"></div></ha-card>`;
      this._html = {};
    }
    const st = this._state;
    const body = (html) => { root.getElementById("body").className = html ? "body" : ""; this._put("body", html); };
    if (!st?.attributes.settings) {
      this._put("scene", "");
      this._put("head", '<div class="big">Lave-vaisselle</div>');
      return body(`<p class="note">${st ? "L'intégration démarre…" : "Ajoute d'abord l'intégration « Lave-vaisselle » dans Paramètres → Appareils et services."}</p>`);
    }
    const a = st.attributes; const stage = st.state;
    root.querySelector("ha-card").style.setProperty("--tint", TINTS[stage] ?? GREY);
    this._put("scene", scene(stage, stage === "termine" ? 1 : this._share(a)));
    this._put("head", this._head(a, stage));
    if (this._config.compact) return body("");
    if (this._tab === "reglages") return body(`<div class="foot"><h3>Réglages</h3><button class="gear" data-do="tab" data-arg="reglages" aria-label="Fermer les réglages">${CLOSE}</button></div>${this._settings(a)}`);
    body(this._care(a) + this._controls(a, stage) + this._month(a));
  }

  _share({ cycle }) {
    if (!cycle) return 0;
    if (cycle.progress !== null && cycle.progress !== undefined) return cycle.progress / 100;
    return cycle.end ? Math.min(1, Math.max(0, (Date.now() - new Date(cycle.at)) / (new Date(cycle.end) - new Date(cycle.at)))) : 0;
  }

  _head(a, stage) {
    const text = (title, sub) => `<div class="big">${title}</div><div class="sub">${sub}</div>`;
    const { cycle, done } = a;
    const name = (p) => esc(a.programs[p] ?? "");
    const left = cycle?.end ? new Date(cycle.end) - Date.now() : 0;
    const join = (...parts) => parts.filter(Boolean).join(", ") || "Lave-vaisselle";
    if (stage === "lavage") {
      return text(left > 3e4 ? `Encore ${lasting(left)}` : "Lavage en cours",
        cycle.lost ? "Home Connect ne répond plus" : join(name(cycle.program), left > 3e4 && `fin à ${clock(cycle.end)}`));
    }
    if (stage === "pause") return text("En pause", a.door === "open" ? "La porte est ouverte" : join(name(cycle?.program)));
    if (stage === "probleme") return text("Arrêté", "Regarde l'écran de l'appareil");
    if (stage === "termine") return text("Terminé", `${day(done.at)} à ${clock(done.at)}, vaisselle propre`);
    if (stage === "differe") return text("Départ différé", a.delayed_end ? `Fin à ${clock(a.delayed_end)}` : "Lave-vaisselle");
    if (stage === "indisponible") return text("Lave-vaisselle", "Home Connect ne répond pas");
    return text(stage === "arret" ? "Éteint" : "Prêt", a.door === "open" ? "Porte ouverte" : "Lave-vaisselle");
  }

  // Uniquement ce qui demande une action : entretien, et tablettes sous le premier seuil.
  _care(a) {
    const n = this._stock;
    const low = n <= Math.max(this._opt("low_first"), this._opt("low_second"));
    const lines = [...a.care, ...(low ? [n ? `Il reste ${plural(n, "tablette")}` : "Plus de tablettes"] : [])];
    return lines.length ? `<div class="warn">${lines.map((t) => `<div>${esc(t)}</div>`).join("")}</div>` : "";
  }

  _controls(a, stage) {
    const has = (name) => a.entities[name];
    const wait = this._busy ? " disabled" : "";
    if (BUSY.includes(stage)) {
      if (a.cycle?.lost) return "";
      const buttons = [
        stage === "lavage" && has("pause") ? `<button class="ghost" data-do="command" data-arg="pause"${wait}>Pause</button>` : "",
        stage === "pause" && has("resume") ? `<button class="go" data-do="command" data-arg="resume"${wait}>Reprendre</button>` : "",
        has("stop") ? `<button class="ghost stop${this._sure ? " sure" : ""}" data-do="stop"${wait}>${this._sure ? "Confirmer l'arrêt" : "Arrêter"}</button>` : "",
      ].join("");
      return buttons ? `<div class="duo">${buttons}</div>` : "";
    }
    if (stage === "indisponible" || !has("active")) return "";
    // Vaisselle propre : la vider d'abord, le choix du prochain programme viendra après.
    if (stage === "termine") return `<button class="go" data-do="command" data-arg="emptied"${wait}>Vaisselle rangée</button>`;
    const program = this._program(a);
    const last = a.history.find((h) => h.program === program && h.finished);
    const list = this._open ? `<div class="tiles">${Object.entries(a.programs).map(([p, name]) => `<button class="tile" data-do="program" data-arg="${esc(p)}" aria-pressed="${p === program}">${kind(p)}${esc(name)}</button>`).join("")}</div>` : "";
    const chips = (a.options[program] ?? []).map(([id, name, on]) => `<button class="chip" data-do="option" data-arg="${esc(id)}" aria-pressed="${this._wait[`${program}/${id}`] ?? on}">${esc(name)}</button>`).join("");
    return `<div class="set"><button class="pick" data-do="open" aria-expanded="${!!this._open}">${program ? kind(program) : ""}<span>${esc(a.programs[program] ?? "Choisir un programme")}${last ? `<small>${lasting(new Date(last.end) - new Date(last.at))} la dernière fois</small>` : ""}</span>${CHEVRON}</button>${list}
      ${chips && !this._open ? `<div class="chips" role="group" aria-label="Options">${chips}</div>` : ""}
      <button class="go" data-do="command" data-arg="start"${wait}>${this._busy === "start" ? "Démarrage…" : "Démarrer"}</button></div>`;
  }

  _program(a) { return this._wait.program ?? a.program; }

  _month(a) {
    const n = a.history.length;
    const gear = `<button class="gear" data-do="tab" data-arg="reglages" aria-label="Réglages">${GEAR}</button>`;
    if (!n) return `<div class="ops"><div class="foot"><span>Réglages</span>${gear}</div></div>`;
    const items = this._all ? a.history.slice(0, 5).map((h) => `<li><div>${day(h.at)}, ${clock(h.at)}<p>${esc(a.programs[h.program] ?? "Programme inconnu")}</p></div><b>${h.finished ? lasting(new Date(h.end) - new Date(h.at)) : "Arrêté"}</b></li>`).join("") : "";
    return `<div class="ops"><div class="foot"><button class="sum" data-do="all" aria-expanded="${!!this._all}">${CHART}<b>${plural(n, "lavage")} en 30 jours</b>${CHEVRON}</button>${gear}</div>${items ? `<ul class="incs">${items}</ul>${n > 5 ? '<p class="note">Les 5 derniers sont affichés.</p>' : ""}` : ""}</div>`;
  }

  _tablets(a) {
    const days = a.days_left && this._wait.stock === undefined ? `<p class="note mid">À ce rythme, encore ${a.days_left} jours environ.</p>` : "";
    return `<div class="count"><button data-do="count" data-arg="-1" aria-label="Une tablette de moins">−</button><output>${this._stock}</output><button data-do="count" data-arg="1" aria-label="Une tablette de plus">+</button></div>${days}
      <button class="ghost" data-do="pack">Ajouter un paquet de ${this._opt("pack")}</button>`;
  }

  /* ---------- réglages ---------- */
  _settings(a) {
    const toggle = (data, on, label, sub = "") => `<label class="tog"><span>${label}${sub ? `<small>${sub}</small>` : ""}</span><input type="checkbox" role="switch" ${data}${on ? " checked" : ""}></label>`;
    const option = (key, label, sub) => toggle(`data-key="${key}"`, this._opt(key), label, sub);
    const step = (key, label, by, none) => { const v = this._opt(key); return `<div class="step"><span>${label}</span><button data-do="step" data-arg="${key}" data-by="-${by}" aria-label="Moins, ${label}">−</button><output>${v || none || v}</output><button data-do="step" data-arg="${key}" data-by="${by}" aria-label="Plus, ${label}">+</button></div>`; };
    const chosen = this._opt("notify");
    const phones = [...new Set([...Object.keys(this._hass.services?.notify ?? {}).filter((s) => s.startsWith("mobile_app_")).map((s) => `notify.${s}`), ...chosen])].sort();
    const label = (p) => { const s = p.replace(/^notify\.(mobile_app_)?/, "").replaceAll("_", " "); return s.replace(/^iphone/i, "iPhone").replace(/^ipad/i, "iPad").replace(/ (\p{L})/gu, (m) => m.toUpperCase()).replace(/^\p{Ll}(?!P(?:hone|ad))/u, (m) => m.toUpperCase()); };
    return `<div class="set"><h3>Tablettes</h3>${this._tablets(a)}${step("pack", "Tablettes par paquet", 1)}${step("low_first", "Prévenir à", 1, "Jamais")}${step("low_second", "Puis à", 1, "Jamais")}</div>
      <div class="set"><h3>Notifications</h3>
      ${option("finished", "Programme terminé")}
      ${option("reminder", "Rappel du soir", "S'il ne tourne pas, avec un bouton pour le démarrer")}
      ${this._opt("reminder") ? `<label>Heure du rappel<input class="field" type="time" required value="${esc(this._opt("reminder_time"))}"></label>` : ""}
      ${option("problem", "Pause oubliée ou panne", "Après 15 min de pause")}
      ${option("care", "Sel, rinçage et entretien")}
      ${a.care_disabled ? `<p class="note">${plural(a.care_disabled, "capteur")} d'entretien ${a.care_disabled > 1 ? "sont désactivés" : "est désactivé"} dans Home Connect.</p><button class="ghost" data-do="care">Activer</button>` : ""}</div>
      <div class="set"><h3>Téléphones</h3>${phones.map((p) => toggle(`data-phone="${esc(p)}"`, chosen.includes(p), esc(label(p)))).join("") || '<p class="note">Aucun téléphone avec l\'application Home Assistant.</p>'}
      ${chosen.length ? '<button class="ghost" data-do="test">Envoyer un essai</button>' : ""}</div>`;
  }
}

if (!customElements.get("lave-vaisselle-card")) {
  customElements.define("lave-vaisselle-card", LaveVaisselleCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "lave-vaisselle-card", name: "Lave-vaisselle", description: "Lavage en cours, tablettes et notifications", preview: true });
  console.info(`lave-vaisselle-card ${VERSION}`);
}
