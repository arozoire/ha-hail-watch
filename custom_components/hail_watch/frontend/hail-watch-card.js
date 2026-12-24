// Hail Watch card: the radar around home, where the storm goes and when it arrives.
// Plain web component, no build and no outside server: map and images come from the integration.

const TEXTS = {
  en: {
    name: "Hail Watch",
    description: "Radar around home, with the storm's path and arrival time",
    calm: "No storms around",
    unknown: "No forecast right now",
    next: "Next 3 hours: hail {hail}%, storm {storm}%",
    around: "Around {time}, in {minutes} minutes",
    arriving: "Arriving now",
    seen: "The radar sees it over the house: {percent}%",
    overhead: "Storm over the house",
    likely: "Probability in the forecast {percent}%",
    gone: "The storm has moved away",
    missed: "It did not reach you",
    open: "Open the radar",
    close: "Close",
    replay: "Replay the last storm",
    demo: "Example: 28 August 2026, seen from Brescia",
    last: "Last hail: {when}",
    cell: "cell {km} km away",
    radar: "Radar at {time}",
    radarDown: "The radar is not answering",
    empty: "The first image arrives within a few minutes",
    dry: "no rain nearby",
    rain: "Rain",
    hail: "Hail",
    play: "Play",
    pause: "Pause",
    time: "Time",
    image: "Rain radar around home",
    missing: "Hail Watch is not set up yet",
    failed: "The radar images could not be loaded",
    entity: "Status sensor",
    range: "Distance shown",
    hide: "Show only when there is a storm",
    showDemo: "Show the example storm",
  },
  it: {
    name: "Hail Watch",
    description: "Radar attorno a casa, con percorso e orario di arrivo del temporale",
    calm: "Nessun temporale",
    unknown: "Previsioni non disponibili",
    next: "Prossime 3 ore: grandine {hail}%, temporale {storm}%",
    around: "Verso le {time}, tra {minutes} minuti",
    arriving: "Sta arrivando",
    seen: "Il radar la vede su casa: {percent}%",
    overhead: "Temporale su casa",
    likely: "Probabilità nelle previsioni {percent}%",
    gone: "Il temporale si è allontanato",
    missed: "Non è arrivato da te",
    open: "Apri il radar",
    close: "Chiudi",
    replay: "Rivedi l'ultimo temporale",
    demo: "Esempio: 28 agosto 2026, visto da Brescia",
    last: "Ultima grandine: {when}",
    cell: "cella a {km} km",
    radar: "Radar delle {time}",
    radarDown: "Il radar non risponde",
    empty: "La prima immagine arriva tra pochi minuti",
    dry: "niente pioggia qui attorno",
    rain: "Pioggia",
    hail: "Grandine",
    play: "Riproduci",
    pause: "Pausa",
    time: "Ora",
    image: "Radar della pioggia attorno a casa",
    missing: "Hail Watch non è ancora configurato",
    failed: "Le immagini del radar non si caricano",
    entity: "Sensore di stato",
    range: "Distanza mostrata",
    hide: "Mostra solo quando c'è un temporale",
    showDemo: "Mostra il temporale di esempio",
  },
  fr: {
    name: "Hail Watch",
    description: "Radar autour de la maison, avec le trajet et l'heure d'arrivée de l'orage",
    calm: "Aucun orage",
    unknown: "Prévisions indisponibles",
    next: "3 prochaines heures : grêle {hail} %, orage {storm} %",
    around: "Vers {time}, dans {minutes} minutes",
    arriving: "Il arrive",
    seen: "Le radar la voit sur la maison : {percent} %",
    overhead: "Orage sur la maison",
    likely: "Probabilité dans les prévisions : {percent} %",
    gone: "L'orage s'est éloigné",
    missed: "Il n'est pas arrivé chez vous",
    open: "Ouvrir le radar",
    close: "Fermer",
    replay: "Revoir le dernier orage",
    demo: "Exemple : 28 août 2026, vu de Brescia",
    last: "Dernière grêle : {when}",
    cell: "cellule à {km} km",
    radar: "Radar de {time}",
    radarDown: "Le radar ne répond pas",
    empty: "La première image arrive dans quelques minutes",
    dry: "pas de pluie aux alentours",
    rain: "Pluie",
    hail: "Grêle",
    play: "Lire",
    pause: "Pause",
    time: "Heure",
    image: "Radar de pluie autour de la maison",
    missing: "Hail Watch n'est pas encore configuré",
    failed: "Les images du radar ne se chargent pas",
    entity: "Capteur d'état",
    range: "Distance affichée",
    hide: "Afficher seulement en cas d'orage",
    showDemo: "Afficher l'orage d'exemple",
  },
};

// [from dBZ, red, green, blue, opacity]
const RAMP = [
  [15, 120, 190, 235, 110],
  [25, 60, 140, 220, 170],
  [33, 40, 160, 110, 190],
  [40, 245, 205, 50, 215],
  [45, 245, 140, 30, 230],
  [50, 225, 55, 40, 240],
  [55, 190, 25, 95, 245],
  [60, 130, 20, 150, 250],
];
const DBZ_SCALE = 3;
const REACH_KM = 125;
const LOOKS = {
  storm_180: ["#fff0c2", "#1c1f21"],
  hail_180: ["#fff0c2", "#1c1f21"],
  storm_60: ["#ffd08a", "#1c1f21"],
  hail_60: ["#ffd08a", "#1c1f21"],
  storm_30: ["#b3261e", "#ffffff"],
  hail_30: ["#b3261e", "#ffffff"],
  storm_now: ["#5e1675", "#ffffff"],
  hail_now: ["#5e1675", "#ffffff"],
  cancelled: ["#dceee0", "#1c1f21"],
  passed: ["#dceee0", "#1c1f21"],
};
const DOTS = { 180: "#e0a100", 60: "#e07b00", 30: "#c9382f", now: "#9440b0" };
const MAPS = {
  light: { sea: "#cfe0ea", land: "#eef0ea", line: "#c3c9bd", water: "#b3d2e4", ink: "#1c1f21", halo: "#ffffff" },
  dark: { sea: "#17242d", land: "#22282b", line: "#3b4448", water: "#1d3a4b", ink: "#f1f3f4", halo: "#111416" },
};
const PLAY = "M4 1.5 16 9 4 16.5z";
const PAUSE = "M3 2h4v14H3zM11 2h4v14h-4z";

const escape = (text) =>
  String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const fill = (text, values) => text.replace(/\{(\w+)\}/g, (_, key) => values[key]);
const textsFor = (hass) => TEXTS[(hass?.locale?.language || "en").split("-")[0]] || TEXTS.en;
const findStatus = (hass) =>
  Object.values(hass.entities || {}).find((e) => e.platform === "hail_watch" && e.translation_key === "status")
    ?.entity_id;

const STYLE = `
:host{display:block}
ha-card{overflow:hidden;height:100%}
button{font:inherit;color:inherit;cursor:pointer}
button:focus-visible,input:focus-visible{outline:3px solid var(--primary-color);outline-offset:2px}
.head{display:block;width:100%;box-sizing:border-box;border:0;padding:14px 16px;text-align:start}
.head b{display:block;font-size:21px;font-weight:700;line-height:1.2}
.head span{display:block;margin-top:2px;font-size:15px;line-height:1.35}
.calm{display:flex;align-items:center;gap:14px;background:none;color:var(--primary-text-color)}
.calm span{color:var(--secondary-text-color)}
.calm svg{flex:none}
.note{display:flex;align-items:center;gap:8px;padding:4px 8px 4px 16px;font-size:14px;color:var(--secondary-text-color);border-bottom:1px solid var(--divider-color)}
.note span{flex:1}
.note button{min-height:44px;padding:0 10px;border:0;background:none;font-weight:500;color:var(--primary-text-color)}
.map{position:relative;overflow:hidden}
.map canvas,.map svg{position:absolute;inset:0;width:100%;height:100%}
.chip{position:absolute;inset-inline-start:10px;bottom:10px;max-width:calc(100% - 40px);padding:6px 10px;border-radius:8px;font-size:13px;font-weight:500;background:var(--card-background-color);color:var(--primary-text-color)}
.bar{display:flex;align-items:center;gap:10px;padding:10px 12px 4px}
.bar button{flex:none;display:flex;align-items:center;justify-content:center;width:44px;height:44px;border:0;border-radius:22px;background:var(--primary-text-color)}
.bar path{fill:var(--card-background-color)}
.bar input{flex:1;min-width:0;height:44px;margin:0;accent-color:var(--primary-text-color)}
.bar output{width:50px;font-size:18px;font-weight:700;text-align:end;font-variant-numeric:tabular-nums}
.scale{display:flex;align-items:center;gap:8px;padding:4px 16px 12px;font-size:13px;color:var(--secondary-text-color)}
.scale i{flex:1;height:8px;border-radius:4px}
.steps{padding:4px 16px;border-top:1px solid var(--divider-color)}
.steps button{display:flex;align-items:center;gap:12px;width:100%;min-height:46px;padding:4px 0;border:0;background:none;text-align:start}
.steps time{flex:none;width:46px;font-weight:700;font-variant-numeric:tabular-nums}
.steps span{flex:1}
.steps i{flex:none;width:12px;height:12px;border-radius:6px}
.actions{display:flex;flex-wrap:wrap;gap:10px;padding:0 16px 14px}
.actions button{flex:1 1 140px;min-height:44px;padding:0 14px;border:1px solid var(--divider-color);border-radius:22px;background:none;font-weight:500}
.foot{padding:12px 16px;border-top:1px solid var(--divider-color);font-size:14px;color:var(--secondary-text-color)}
.empty{padding:24px 16px;color:var(--secondary-text-color)}
[hidden]{display:none!important}
`;

class HailWatchCard extends HTMLElement {
  static getStubConfig() {
    return {};
  }

  static getConfigForm() {
    const texts = textsFor(document.querySelector("home-assistant")?.hass);
    const label = { entity: texts.entity, range: texts.range, only_when_active: texts.hide, demo: texts.showDemo };
    return {
      schema: [
        { name: "entity", selector: { entity: { filter: [{ integration: "hail_watch", domain: "sensor" }] } } },
        {
          name: "range",
          default: 80,
          selector: {
            select: { mode: "dropdown", options: [40, 80, 120].map((km) => ({ value: String(km), label: `${km} km` })) },
          },
        },
        { name: "only_when_active", selector: { boolean: {} } },
        { name: "demo", selector: { boolean: {} } },
      ],
      computeLabel: (field) => label[field.name] || field.name,
    };
  }

  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._index = 0;
    this._shots = [];
    this._steps = [];
    this._show = "now";
    this._open = false;
    this._request = 0;
  }

  setConfig(config) {
    const range = Number(config.range ?? 80);
    if (!(range >= 20 && range <= 120)) throw new Error("range: 20-120 km");
    this._config = { ...config, range };
    this._show = config.demo ? "demo" : "now";
    this._base = undefined;
    this._shots = [];
    this._built = undefined;
    if (this._hass) this._refresh();
  }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    if (!this._config) return;
    const id = this._config.entity || findStatus(hass);
    const changed = !old || id !== this._id || old.states[id] !== hass.states[id];
    this._id = id;
    if (changed) this._refresh();
    else if (old.themes?.darkMode !== hass.themes?.darkMode || old.locale !== hass.locale) this._render();
  }

  connectedCallback() {
    this._observer = new ResizeObserver(() => this._drawMap());
    this._observer.observe(this);
    if (this._hass && this._config) this._refresh();
  }

  disconnectedCallback() {
    this._observer?.disconnect();
    this._stop();
  }

  getCardSize() {
    return this._mapShown() ? 10 : 3;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  // ---- data

  get _state() {
    return this._hass?.states[this._id];
  }

  _active() {
    return Boolean(LOOKS[this._state?.state]) && !["passed", "cancelled"].includes(this._state.state);
  }

  _mapShown() {
    return this._show !== "now" || this._open || this._active();
  }

  async _refresh() {
    const asleep = this._config.only_when_active && this._show === "now" && !this._active() && !this._open;
    const hide = Boolean(asleep && !this.closest("hui-card-edit-mode, hui-dialog-edit-card"));
    this.style.display = hide ? "none" : "";
    this.toggleAttribute("hidden", hide);
    this._render();
    if (!this._hass || (!this._id && this._show !== "demo")) return;
    // With the map closed only a change of state matters: it can leave a storm to look at again.
    const image = this._mapShown() ? this._state?.attributes.radar_time : "";
    const stamp = this._show === "now" ? `now ${this._state?.state} ${image}` : this._show;
    if (this._loaded === stamp) return;
    const request = ++this._request;
    const demo = this._show === "demo";
    try {
      if (this._mapShown() && this._baseFor !== demo) {
        this._base = await this._hass.callWS({ type: "hail_watch/basemap", demo });
        this._baseFor = demo;
      }
      const data = await this._hass.callWS({ type: "hail_watch/radar", show: this._show });
      if (request !== this._request) return; // a newer request is on its way
      const live = this._index >= this._shots.length - 1;
      const shown = this._shots[this._index]?.minute;
      const fresh = this._loaded?.split(" ")[0] !== this._show;
      this._shots = data.shots;
      this._steps = data.steps;
      this._hasLast = data.last;
      const same = data.shots.findIndex((s) => s.minute === shown);
      this._index = data.shots.length - 1;
      if (this._show !== "now" && fresh) {
        const first = data.shots.findIndex((s) => /_(60|30|now)$/.test(s.phase));
        this._index = Math.max(0, first);
      } else if (!live && same >= 0) this._index = same;
      this._loaded = stamp;
      this._error = false;
      this._images = await Promise.all(data.shots.map((s) => this._image(s)));
      if (request === this._request) this._render();
    } catch (err) {
      if (request !== this._request) return;
      console.warn("Hail Watch card", err);
      this._error = true;
      this._render();
    }
  }

  async _image(shot) {
    this._cache ??= new Map();
    const key = `${this._show === "demo"} ${shot.minute}`;
    if (!this._cache.has(key)) {
      const image = new Image();
      image.src = `data:image/png;base64,${shot.image}`;
      await image.decode();
      this._cache.set(key, image);
      if (this._cache.size > 160) this._cache.delete(this._cache.keys().next().value);
    }
    return this._cache.get(key);
  }

  // Whether there is rain in the part of the image that the map shows.
  _isWet(image) {
    this._wet ??= new WeakMap();
    const range = this._config.range;
    if (this._wet.get(image)?.range !== range) {
      const side = 2 * range + 1;
      const canvas = document.createElement("canvas");
      canvas.width = canvas.height = side;
      const context = canvas.getContext("2d", { willReadFrequently: true });
      context.drawImage(image, range - REACH_KM, range - REACH_KM);
      const data = context.getImageData(0, 0, side, side).data;
      let wet = false;
      for (let i = 0; i < data.length && !wet; i += 4) wet = data[i] / DBZ_SCALE >= RAMP[0][0];
      this._wet.set(image, { range, wet });
    }
    return this._wet.get(image).wet;
  }

  _view(show, open) {
    this._stop();
    this._show = show;
    this._open = open;
    this._shots = [];
    this._steps = [];
    this._loaded = undefined;
    this._refresh();
  }

  // ---- texts

  _clock(minute) {
    const { language, time_format: format, time_zone: zone } = this._hass.locale;
    const options = { hour: "2-digit", minute: "2-digit" };
    if (format === "12") options.hour12 = true;
    else if (format === "24") options.hourCycle = "h23";
    if (zone === "server" || this._show === "demo") options.timeZone = this._hass.config.time_zone;
    if (this._show === "demo") options.timeZone = "Europe/Rome";
    return new Date(minute * 60000).toLocaleTimeString(language, options);
  }

  _day(iso) {
    return new Date(iso).toLocaleString(this._hass.locale.language, {
      day: "numeric",
      month: "long",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  _phaseName(phase) {
    const key = `component.hail_watch.entity.sensor.status.state.${phase}`;
    return this._hass.localize(key) || phase;
  }

  _summary(phase, eta, at, percent, homeHail) {
    const texts = textsFor(this._hass);
    if (phase === "passed") return texts.gone;
    if (phase === "cancelled") return texts.missed;
    if (phase.endsWith("_now")) return homeHail ? fill(texts.seen, { percent: homeHail }) : texts.overhead;
    const when =
      eta == null ? "" : eta <= 3 ? texts.arriving : fill(texts.around, { time: this._clock(at + eta), minutes: eta });
    const chance = percent && phase.endsWith("_180") ? fill(texts.likely, { percent }) : "";
    return [when, chance].filter(Boolean).join(". ");
  }

  // ---- drawing

  _render() {
    if (!this._hass || !this._config) return;
    const texts = textsFor(this._hass);
    const shown = this._mapShown();
    const state = this._state;
    const demo = this._show === "demo";
    const built = [shown, this._show, this._shots.length > 0, this._error, !state, this._steps.length].join();
    if (this._built !== built) {
      this._built = built;
      const scale = RAMP.map(([, r, g, b], i) => `rgb(${r},${g},${b}) ${i * 12.5}% ${(i + 1) * 12.5}%`).join(",");
      let body = "";
      if (!state && !demo) body = `<div class="empty">${texts.missing}</div>`;
      else {
        body = `<button type="button" class="head"></button>`;
        if (this._show !== "now") {
          body += `<div class="note"><span>${demo ? texts.demo : texts.replay}</span>`;
          body += this._config.demo ? "</div>" : `<button type="button" data-do="close">${texts.close}</button></div>`;
        }
        if (shown && this._error) body += `<div class="empty">${texts.failed}</div>`;
        else if (shown)
          body += `<div class="map"><canvas role="img" aria-label="${texts.image}"></canvas><svg aria-hidden="true"></svg><div class="chip"></div></div>
<div class="bar"><button type="button" data-do="play"><svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><path></path></svg></button><input type="range" min="0" aria-label="${texts.time}"><output></output></div>
<div class="scale"><span>${texts.rain}</span><i style="background:linear-gradient(90deg,${scale})"></i><span>${texts.hail}</span></div>
<div class="steps"></div>`;
        body += `<div class="actions"></div><div class="foot"></div>`;
      }
      this.shadowRoot.innerHTML = `<style>${STYLE}</style><ha-card>${body}</ha-card>`;
      this._bind();
    }
    if (!state && !demo) return;
    this._drawHead();
    this._drawActions();
    this._drawSteps();
    this._drawMap();
  }

  _bind() {
    const root = this.shadowRoot;
    root.querySelector(".head")?.addEventListener("click", () => {
      if (this._id)
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { bubbles: true, composed: true, detail: { entityId: this._id } }),
        );
    });
    root.querySelector("[data-do=close]")?.addEventListener("click", () => this._view("now", false));
    root.querySelector("[data-do=play]")?.addEventListener("click", () => (this._timer ? this._stop(true) : this._play()));
    root.querySelector(".bar input")?.addEventListener("input", (event) => this._go(Number(event.target.value)));
  }

  _drawHead() {
    const texts = textsFor(this._hass);
    const head = this.shadowRoot.querySelector(".head");
    const attributes = this._state?.attributes || {};
    const shot = this._shots[this._index];
    const past = shot && (this._show !== "now" || this._index < this._shots.length - 1);
    const phase = past ? shot.phase : this._show === "now" ? this._state.state : "clear";
    const look = LOOKS[phase];
    head.classList.toggle("calm", !look);
    head.style.background = look ? look[0] : "";
    head.style.color = look ? look[1] : "";
    if (look) {
      const live = attributes.radar_time ? new Date(this._state.last_updated).getTime() / 60000 : Date.now() / 60000;
      const said = this._steps.findLast((s) => s.phase === phase && s.at <= (shot?.at ?? Infinity));
      const text = past
        ? this._summary(phase, shot.eta, shot.at, said?.probability, shot.home_hail)
        : this._summary(
            phase,
            attributes.eta_minutes,
            Math.round(live),
            phase.startsWith("hail") ? attributes.forecast_hail : attributes.forecast_storm,
            attributes.home_hail_probability,
          );
      head.innerHTML = `<b>${escape(this._phaseName(phase))}</b><span>${escape(text)}</span>`;
      return;
    }
    const known = attributes.forecast_hail != null;
    const text =
      this._show !== "now"
        ? ""
        : known
          ? fill(texts.next, { hail: attributes.forecast_hail, storm: attributes.forecast_storm })
          : texts.unknown;
    head.innerHTML = `<svg width="40" height="40" viewBox="0 0 40 40" aria-hidden="true"><circle cx="20" cy="20" r="18" fill="#dceee0"></circle><path d="M12 20.5 17.5 26 28.5 14.5" fill="none" stroke="#1d6b34" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round"></path></svg><div><b>${escape(texts.calm)}</b><span>${escape(text)}</span></div>`;
  }

  _drawActions() {
    const texts = textsFor(this._hass);
    const actions = this.shadowRoot.querySelector(".actions");
    const buttons = [];
    if (this._show === "now" && !this._active())
      buttons.push(this._open ? [texts.close, "now", false] : [texts.open, "now", true]);
    if (this._show === "now" && this._hasLast) buttons.push([texts.replay, "last", false]);
    actions.hidden = !buttons.length;
    actions.replaceChildren(
      ...buttons.map(([label, show, open]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.textContent = label;
        button.addEventListener("click", () => this._view(show, open));
        return button;
      }),
    );
    const foot = this.shadowRoot.querySelector(".foot");
    const lastId = Object.values(this._hass.entities || {}).find(
      (e) => e.platform === "hail_watch" && e.translation_key === "last_hail",
    )?.entity_id;
    const last = this._hass.states[lastId]?.state;
    foot.hidden = this._show !== "now" || !last || Number.isNaN(Date.parse(last));
    if (!foot.hidden) foot.textContent = fill(texts.last, { when: this._day(last) });
  }

  _drawSteps() {
    const box = this.shadowRoot.querySelector(".steps");
    if (!box) return;
    box.hidden = !this._steps.length;
    box.replaceChildren(
      ...this._steps.map((step) => {
        const button = document.createElement("button");
        const kind = step.phase.split("_")[1];
        const percent = step.probability ? ` ${step.probability}%` : "";
        button.type = "button";
        button.innerHTML = `<time>${this._clock(step.at)}</time><span>${escape(this._phaseName(step.phase) + percent)}</span><i style="background:${DOTS[kind] || "#2f8a4a"}" aria-hidden="true"></i>`;
        button.addEventListener("click", () => {
          const index = this._shots.findIndex((s) => s.at >= step.at);
          this._go(index < 0 ? this._shots.length - 1 : index);
        });
        return button;
      }),
    );
  }

  _drawMap() {
    const map = this.shadowRoot.querySelector(".map");
    if (!map) return;
    const width = map.clientWidth;
    if (!width) return;
    const texts = textsFor(this._hass);
    const range = this._config.range;
    const height = Math.round(Math.min(width * 0.86, 460));
    const scale = width / (2 * range);
    const dark = Boolean(this._hass.themes?.darkMode);
    const colors = dark ? MAPS.dark : MAPS.light;
    const x = (km) => width / 2 + km * scale;
    const y = (km) => height / 2 - km * scale;
    map.style.height = `${height}px`;
    map.style.background = colors.sea;
    const shot = this._shots[this._index];
    this._drawRadar(map.querySelector("canvas"), width, height, scale);

    const line = (points, closed) => {
      let path = "";
      for (let i = 0; i < points.length; i += 2)
        path += `${i ? "L" : "M"}${x(points[i]).toFixed(1)},${y(points[i + 1]).toFixed(1)}`;
      return path + (closed ? "Z" : "");
    };
    const key = [width, range, dark, this._baseFor].join();
    if (this._base && this._groundKey !== key) {
      const draw = (name, style, closed = true) =>
        `<path d="${this._base[name].map((s) => line(s, closed)).join("")}" ${style}></path>`;
      this._ground = [
        draw("land", `fill="${colors.land}" stroke="${colors.line}" stroke-width="1.5"`),
        draw("provinces", `fill="none" stroke="${colors.line}"`),
        draw("rivers", `fill="none" stroke="${colors.water}" stroke-width="1.2"`, false),
        draw("lakes", `fill="${colors.water}"`),
      ].join("");
      // Largest towns first; a name that would touch another, or the house, stays out.
      const taken = [[width / 2 - 24, height / 2 - 20, width / 2 + 24, height / 2 + 20]];
      this._towns = this._base.towns
        .map(([name, east, north]) => {
          const [cx, cy, half] = [x(east), y(north), name.length * 3.8 + 4];
          const box = [cx - half, cy - 9, cx + half, cy + 9];
          if (box[0] < 4 || box[2] > width - 4 || box[1] < 4 || box[3] > height - 44) return "";
          if (taken.some((t) => box[0] < t[2] && box[2] > t[0] && box[1] < t[3] && box[3] > t[1])) return "";
          taken.push([box[0] - 10, box[1] - 6, box[2] + 10, box[3] + 6]);
          return `<text x="${cx.toFixed(1)}" y="${(cy + 4.5).toFixed(1)}">${escape(name)}</text>`;
        })
        .join("");
      this._groundKey = key;
    }
    const step = range <= 50 ? 15 : 30;
    const rings = [step, 2 * step]
      .map((km) => {
        const label = this._hass.config.unit_system?.length === "mi" ? `${Math.round(km / 1.609)} mi` : `${km} km`;
        return `<circle cx="${width / 2}" cy="${height / 2}" r="${km * scale}" fill="none" stroke="${colors.ink}" stroke-opacity=".3" stroke-dasharray="3 4"></circle><text x="${width / 2 + 3}" y="${height / 2 - km * scale - 4}" text-anchor="start" font-weight="400">${label}</text>`;
      })
      .join("");
    // Two layers: the ground goes under the radar, names and arrow over it.
    let ground = map.querySelector(".ground");
    if (!ground) {
      ground = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      ground.classList.add("ground");
      ground.setAttribute("aria-hidden", "true");
      map.prepend(ground);
    }
    if (ground.dataset.key !== this._groundKey) {
      ground.innerHTML = this._ground || "";
      ground.dataset.key = this._groundKey;
    }
    const over = map.querySelector("svg:not(.ground)");
    over.innerHTML = `<g font-size="13" font-weight="500" text-anchor="middle" fill="${colors.ink}" stroke="${colors.halo}" stroke-width="3" paint-order="stroke" stroke-linejoin="round">${this._towns || ""}</g>
<g font-size="13" fill="${colors.ink}" stroke="none">${rings}</g>${this._arrow(shot, x, y, colors)}
<circle cx="${width / 2}" cy="${height / 2}" r="15" fill="${colors.halo}" stroke="${colors.ink}" stroke-width="2"></circle>
<path transform="translate(${width / 2} ${height / 2})" d="M-8.5 .5 0-7.5 8.5 .5M-6-1v8H6v-8" fill="none" stroke="${colors.ink}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"></path>`;

    const chip = map.querySelector(".chip");
    const down = this._show === "now" && this._state?.attributes.radar_ok === false;
    const parts = shot ? [fill(texts.radar, { time: this._clock(shot.minute) })] : [this._loaded ? texts.empty : ""];
    if (down) parts.unshift(texts.radarDown);
    if (shot?.cell) parts.push(fill(texts.cell, { km: Math.round(Math.hypot(...shot.cell)) }));
    else if (shot && this._images?.[this._index] && !this._isWet(this._images[this._index])) parts.push(texts.dry);
    chip.textContent = parts.filter(Boolean).join(", ");
    chip.hidden = !chip.textContent;
    const bar = this.shadowRoot.querySelector(".bar");
    // With a dry sky all the images are the same: playing them would seem broken.
    bar.hidden = this._shots.length < 2 || !this._images?.some((image) => this._isWet(image));
    const input = bar.querySelector("input");
    input.max = Math.max(0, this._shots.length - 1);
    input.value = this._index;
    const time = shot ? this._clock(shot.at) : "";
    input.setAttribute("aria-valuetext", time);
    bar.querySelector("output").textContent = time;
    bar.querySelector("path").setAttribute("d", this._timer ? PAUSE : PLAY);
    bar.querySelector("button").setAttribute("aria-label", this._timer ? texts.pause : texts.play);
  }

  _drawRadar(canvas, width, height, scale) {
    const ratio = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
    const image = this._images?.[this._index];
    if (!image || !this._shots.length) return;
    const context = canvas.getContext("2d", { willReadFrequently: true });
    const side = (2 * REACH_KM + 1) * scale * ratio;
    // Enlarged while still in dBZ, coloured after: the edges stay sharp instead of turning to squares.
    context.imageSmoothingQuality = "high";
    context.drawImage(image, (canvas.width - side) / 2, (canvas.height - side) / 2, side, side);
    const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
    const data = pixels.data;
    const table = Array.from({ length: 256 }, (_, v) => RAMP.findLast(([from]) => v / DBZ_SCALE >= from));
    for (let i = 0; i < data.length; i += 4) {
      const color = data[i + 3] ? table[data[i]] : undefined;
      data[i] = color?.[1] ?? 0;
      data[i + 1] = color?.[2] ?? 0;
      data[i + 2] = color?.[3] ?? 0;
      data[i + 3] = color?.[4] ?? 0;
    }
    context.putImageData(pixels, 0, 0);
  }

  _arrow(shot, x, y, colors) {
    if (!shot?.cell || !shot.velocity || ["passed", "cancelled"].includes(shot.phase)) return "";
    const speed = Math.hypot(...shot.velocity);
    const distance = Math.hypot(...shot.cell);
    if (speed < 5 || distance < 6) return "";
    const hours = Math.min(40, Math.max(14, (distance / speed) * 60)) / 60;
    const [x1, y1] = [x(shot.cell[0]), y(shot.cell[1])];
    const [x2, y2] = [x(shot.cell[0] + shot.velocity[0] * hours), y(shot.cell[1] + shot.velocity[1] * hours)];
    const angle = Math.atan2(y2 - y1, x2 - x1);
    const point = (r, t) => `${(x2 + r * Math.cos(angle + t)).toFixed(1)},${(y2 + r * Math.sin(angle + t)).toFixed(1)}`;
    const ends = `x1="${x1.toFixed(1)}" y1="${y1.toFixed(1)}" x2="${x2.toFixed(1)}" y2="${y2.toFixed(1)}" stroke-linecap="round"`;
    return `<line ${ends} stroke="${colors.halo}" stroke-width="7"></line><line ${ends} stroke="${colors.ink}" stroke-width="3"></line><polygon points="${point(10, 0)} ${point(8, 2.4)} ${point(8, -2.4)}" fill="${colors.ink}" stroke="${colors.halo}" stroke-width="1.5"></polygon>`;
  }

  // ---- time bar

  _go(index) {
    this._stop();
    this._index = index;
    this._drawHead();
    this._drawMap();
  }

  _play() {
    if (this._index >= this._shots.length - 1) this._index = 0;
    this._timer = setInterval(() => {
      this._index += 1;
      if (this._index >= this._shots.length - 1) {
        this._index = this._shots.length - 1;
        this._stop();
      }
      this._drawHead();
      this._drawMap();
    }, 450);
    this._drawHead();
    this._drawMap();
  }

  _stop(draw) {
    clearInterval(this._timer);
    this._timer = undefined;
    if (draw) this._drawMap();
  }
}

if (!customElements.get("hail-watch-card")) {
  customElements.define("hail-watch-card", HailWatchCard);
  const texts = TEXTS[(navigator.language || "en").split("-")[0]] || TEXTS.en;
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "hail-watch-card",
    name: texts.name,
    description: texts.description,
    preview: true,
    documentationURL: "https://github.com/arozoire/ha-hail-watch",
  });
}
