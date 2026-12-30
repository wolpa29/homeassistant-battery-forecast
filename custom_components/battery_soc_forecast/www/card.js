/** Battery Forecast · standalone dashboard card. No network or device actions. */
(() => {
  const tag = "battery-soc-forecast-card";
  const editorTag = tag + "-editor";
  const cardName = "Battery Forecast";
  const cardDescription = document.documentElement.lang.startsWith("de")
    ? "Ladestand, Reserve und voraussichtliche Ladezeiten."
    : "State of charge, reserve and forecast times.";
  const sensorId = /^sensor\.[a-z0-9_]+$/;
  const defaultIds = ["sensor.battery_forecast", "sensor.battery_soc_forecast"];
  const HOUR = 3600000;
  const valid = (value) =>
    (typeof value === "number" || (typeof value === "string" && value.trim() !== "")) &&
    Number.isFinite(Number(value));
  const percent = (value) => valid(value) && value >= 0 && value <= 100;
  const offline = (s) => !s || s.state === "unavailable" || s.state === "unknown";

  // The PV power sensor also has a forecast array. A valid charge curve must
  // have percent units, both configured limits and increasing timestamps.
  function points(entity) {
    const attrs = entity?.attributes;
    if (
      attrs?.unit_of_measurement !== "%" || !percent(entity.state) ||
      !percent(attrs.min_soc_limit) || !percent(attrs.max_soc_limit) ||
      Number(attrs.min_soc_limit) >= Number(attrs.max_soc_limit) ||
      !Array.isArray(attrs.forecast) || attrs.forecast.length < 2
    ) return [];
    const result = [];
    for (const row of attrs.forecast) {
      if (!Array.isArray(row) || row.length !== 2 ||
          typeof row[0] !== "string" || !percent(row[1])) return [];
      const stamp = Date.parse(row[0]);
      if (!Number.isFinite(stamp) || stamp <= result.at(-1)?.[0]) return [];
      result.push([stamp, Number(row[1])]);
    }
    return result;
  }
  const candidates = (hass) => Object.values(hass.states)
    .filter((s) => sensorId.test(s.entity_id) && points(s).length);
  function defaults(hass) {
    const sensors = candidates(hass);
    const entity = defaultIds.find((id) => sensors.some((s) => s.entity_id === id)) ||
      sensors[0]?.entity_id || defaultIds.find((id) => hass.states[id] && offline(hass.states[id]));
    return { entity: entity || defaultIds[0] };
  }
  function describe({ attrs, entity, rows, t, when, number, now, stat }) {
    const minimum = Number(attrs.min_soc_limit);
    const maximum = Number(attrs.max_soc_limit);
    const end = rows.at(-1)?.[0];
    const elapsed = end <= now;
    // A linear projection ends exactly at the limit. The actual battery may
    // slow down before reaching it, so do not claim a new measurement.
    const ended = elapsed && attrs.mode_key === "linear" &&
      [attrs.full_at_iso, attrs.empty_at_iso].some((stamp) => Date.parse(stamp) === end);
    const modes = {
      advanced: t("PV und Verbrauch", "Solar and load"),
      linear: t("Linear", "Linear"),
      full: maximum < 100 ? t("Ladegrenze erreicht", "At charge limit") : t("Voll", "Full"),
      idle: t("Ruhezustand", "Idle"),
      empty: t("Reserve erreicht", "At reserve"),
    };
    const shortened = attrs.coverage_shortened ?? (attrs.reason === "pv_gap");
    const warning = attrs.status === "linear_fallback" ? t("Ersatzprognose", "Fallback") :
      shortened ? t("Verkürzt", "Shortened") : null;
    // A cached forecast can independently end early at a gap.
    const reason = {
      pv_cached: t("PV gespeichert", "Cached PV"),
      pv_partial: t("PV eingeschränkt", "Partial PV"),
      invalid_load: t("Verbrauch fehlt", "Load missing"),
      pv_gap: t("PV-Lücke", "PV gap"),
      invalid_pv: t("PV ungültig", "Invalid PV"),
      pv_expired: t("PV abgelaufen", "Expired PV"),
      pv_unavailable: t("PV fehlt", "PV missing"),
    }[attrs.pv_condition || attrs.reason];
    const mode = modes[attrs.mode_key] || t("Prognose", "Forecast");
    const generated = when(rows[0]?.[0]);
    const status = elapsed ? [
      ended ? t("Prognoseende erreicht", "Forecast ended") : t("Prognose abgelaufen", "Forecast expired"),
      when(end),
    ] : [warning || (reason ? null : mode), reason, generated];
    const powerIssue = {
      conflicting_power: t("Laden und Entladen gleichzeitig gemeldet", "Conflicting battery readings"),
      power_unavailable: t("Batterieleistung fehlt", "Battery power unavailable"),
      invalid_power: t("Batterieleistung ungültig", "Invalid battery power"),
    }[attrs.power_issue];
    const method = {
      instant: t("Messwert", "Live"),
      smoothed: t("Geglättet", "Smoothed"),
      profile: t("Profil", "Profile"),
    }[attrs.load_method];
    const hint = (title, text) =>
      `<div class="hint"><span>${html(title)}</span><span>${html(text)}</span></div>`;
    const load = attrs.mode_key === "advanced" && valid(attrs.household_w) && attrs.household_w >= 0
      ? hint([t("Hauslast", "Home load"), method].filter(Boolean).join(" · "), number(attrs.household_w, 0) + " W")
      : "";
    return {
      title: t("Batteriespeicher", "Battery storage"),
      unit: "%",
      value: number(entity?.state),
      status: status.filter(Boolean).join(" · "),
      warning: warning || reason || powerIssue || (elapsed && !ended),
      rows,
      minimum,
      maximum,
      ranges: rows.length && rows.at(-1)[0] - rows[0][0] > 24 * HOUR ? [12, 24] : [6, 12],
      initial: 24,
      legend:
        `<span><i></i>${t("Ladestand", "Charge level")}</span>` +
        (minimum > 0
          ? `<span><i class="dashed"></i>${t("Reserve", "Reserve")} ${number(minimum)} %</span>`
          : "") +
        (maximum < 100
          ? `<span><i class="dashed limit"></i>${t("Ladegrenze", "Charge limit")} ${number(maximum)} %</span>`
          : ""),
      footer:
        stat(
          maximum < 100 ? t("Ladegrenze um", "Limit at") : t("Voll um", "Full at"),
          when(Date.parse(attrs.full_at_iso)),
        ) +
        stat(t("Reserve um", "Reserve at"), when(Date.parse(attrs.empty_at_iso))) +
        stat(t("Am Ende", "End level"), number(rows.at(-1)?.[1]), "%"),
      note: `<div class="summary">${load}${
        elapsed ? hint(t("Neue Messung ausstehend", "Awaiting update"), t("Stand ", "As of ") + generated)
                : hint(t("Prognose bis", "Forecast until"), when(end))
      }${powerIssue ? `<div class="issue">${html(powerIssue)}</div>` : ""}</div>`,
      colors: `ha-card {--accent:#159e83;--ink:#0b8069;--reference:#8394a6;--limit:#5689b7}
        ha-card.dark {--accent:#48d5b1;--ink:#5fe0bc;--reference:#9eb0c4;--limit:#7abdf7}`,
      icon: `<svg viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round">
        <rect x="2.5" y="7" width="21" height="14" rx="3.1"/><path d="M26 12.4v3.2"/>
        <path d="M6 17C9.4 17 9.4 11 12.7 11H15C17 11 17.4 15 20 15"/></svg>`,
    };
  }
  const html = (text) =>
    String(text ?? "").replace(
      /[&<>"']/g,
      (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
    );
  const localeDE = () => (document.documentElement.lang || navigator.language).startsWith("de");

  const css = `
    :host {display:block; min-width:0; color:var(--primary-text-color,#202931); container-type:inline-size}
    ha-card {display:flex;flex-direction:column;box-sizing:border-box;min-height:100%;padding:20px;
      color:inherit;--soft:color-mix(in srgb,currentColor 7%,transparent);
      --muted:var(--secondary-text-color,#627182);--surface:var(--ha-card-background,var(--card-background-color,#fff));
      font-variant-numeric:tabular-nums;line-height:1.35;--warn:#a45410;--ok:#208769}
    ha-card.dark {--warn:#ffc078;--ok:#5bd1a3}
    button {border:0;background:none;color:inherit;font:inherit;cursor:pointer;margin:0;padding:0}
    button:focus-visible, .plot:focus-visible {outline:2px solid var(--primary-color,#178cd2);outline-offset:3px}
    .head,.reading,.key,.foot,.switcher,.hint,.title,.value {display:flex;align-items:center}
    .head,.reading,.foot,.hint {justify-content:space-between}
    .head {gap:12px;width:100%;text-align:left;border-radius:10px}
    .icon {flex:none;display:grid;place-items:center;width:42px;height:42px;border-radius:14px;
      background:color-mix(in srgb,var(--accent) 15%,transparent);color:var(--ink)}
    .icon svg {width:26px;height:26px}
    .title {flex-direction:column;align-items:start;gap:3px;flex:auto;min-width:0}
    .name,.label,.stat strong {overflow:hidden;white-space:nowrap;text-overflow:ellipsis;max-width:100%}
    .sub {overflow-wrap:anywhere}
    .name {font-size:16px;letter-spacing:-.25px;font-weight:600}
    .sub,.key,.label,.hint {font-size:12px;color:var(--muted)}
    .sub::before {content:"";display:inline-block;vertical-align:2px;width:6px;height:6px;border-radius:50%;
      margin-inline-end:7px;background:var(--ok)}
    .warning .sub::before {background:var(--warn)}
    .more {flex:none;color:var(--muted);width:20px;height:20px}
    .head:hover .more {color:var(--ink)}
    .reading {gap:8px;margin:18px 0 12px}
    .value {align-items:baseline;font-size:clamp(32px,9cqw,42px);font-weight:550;letter-spacing:-1.6px;line-height:1.1}
    .value small {font-size:18px;font-weight:450;margin-inline-start:6px;letter-spacing:0;color:var(--muted)}
    .switcher {background:var(--soft);border-radius:11px;padding:3px;gap:1px}
    .switcher button {min-width:46px;padding:7px 9px;border-radius:8px;font-size:12px;color:var(--muted);font-weight:550}
    .switcher button:hover {color:var(--ink)}
    .switcher [aria-pressed=true] {background:var(--surface);color:inherit;box-shadow:0 1px 3px #0001}
    .plot {position:relative;min-height:136px;flex:auto;outline-offset:0;touch-action:pan-y;
      margin:2px 0 0;cursor:crosshair;outline:none;border-radius:4px;direction:ltr}
    .plot svg {display:block;position:absolute;inset:0;width:100%;height:100%;overflow:visible}
    .plot text {fill:var(--muted);font-family:inherit;font-size:11px}
    .axis {stroke:currentColor;opacity:.10}
    .line {stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round;fill:none;stroke:var(--accent)}
    .tip {max-width:100%;box-sizing:border-box;position:absolute;display:none;pointer-events:none;top:3px;white-space:nowrap;font-size:12px;
      background:var(--primary-text-color,#202931);color:var(--surface);padding:6px 9px;border-radius:8px;line-height:1.6}
    .guide {display:none;pointer-events:none}
    .key {gap:15px;flex-wrap:wrap;row-gap:5px;margin:9px 0 18px;font-size:11.5px}
    .key span {display:flex;align-items:center;gap:5px}
    i {display:inline-block;width:15px;border-top:solid 3px var(--accent);border-radius:2px}
    .dashed {border-top:2px dashed var(--reference)}
    .dashed.limit {border-color:var(--limit)}
    .foot {align-items:stretch;border-top:1px solid var(--soft);padding-top:15px;gap:5px}
    .stat {min-width:0;text-align:start}
    .stat strong,.label {display:block}
    .stat strong {font-size:clamp(15px,4cqw,19px);font-weight:570;letter-spacing:-.3px;margin-top:3px}
    .stat small {font-size:12px;font-weight:450;color:var(--muted);letter-spacing:0}
    .summary {display:grid;gap:6px;margin:14px 0 -4px;padding-top:12px;border-top:1px solid var(--soft)}
    .hint {gap:10px}
    .hint span:last-child {white-space:nowrap}
    .issue {color:var(--warn);font-size:12px}
    .empty {display:grid;place-content:center;min-height:160px;color:var(--muted);padding:0 12px;text-align:center}
    @container (max-width:365px) {
      ha-card {padding:15px}
      .switcher button {min-width:39px;padding:8px 6px}
      .key {gap:9px;font-size:11px}
      .label {font-size:11px}
      .value small {font-size:16px}
    }
    @container (max-width:288px) {
      .head {gap:7px}
      .icon {width:34px;height:34px;border-radius:11px}
      .name {font-size:15px}
      .reading,.foot {flex-wrap:wrap;gap:12px}
      .stat {min-width:40%}
      .key {margin-bottom:12px}
    }
  `;

  // A domain-only entity selector would also list the PV source and all the
  // battery's auxiliary sensors. Use the same validation as the card itself.
  class ForecastEditor extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({ mode: "open" });
      root.innerHTML = `<style>
        :host,label{display:grid;gap:8px;color:var(--primary-text-color);font-size:14px}
        :host{gap:16px}
        select,input{font:inherit;color:inherit;border:1px solid var(--divider-color,#8886);
          border-radius:11px;padding:11px 12px;min-width:0;background:var(--card-background-color,#fff)}
        label{min-width:0}
      </style>
      <label><span></span><select required data-key="entity"></select></label>
      <label><span></span><input type="text" data-key="name"></label>`;
      this.select = root.querySelector("select");
      this.titleInput = root.querySelector("input");
      root.addEventListener("change", ({ target }) => {
        const key = target.dataset.key;
        const config = { ...this.config };
        if (target.value) config[key] = target.value;
        else delete config[key];
        this.setConfig(config);
        this.dispatchEvent(new CustomEvent("config-changed", {
          detail: { config }, bubbles: true, composed: true,
        }));
      });
    }
    setConfig(config) {
      this.config = { ...config };
      if (this.titleInput.value !== (config.name ?? "")) this.titleInput.value = config.name ?? "";
      this.select.value = config.entity || "";
      if (this.select.selectedIndex < 0) this.select.selectedIndex = 0;
    }
    set hass(hass) {
      const lang = hass.locale?.language || hass.language || navigator.language;
      const t = (de, en) => lang.startsWith("de") ? de : en;
      const options = candidates(hass).map((s) => [
        s.entity_id, s.attributes.friendly_name || s.entity_id,
      ]);
      const signature = JSON.stringify([lang, options]);
      if (signature === this.signature) return;
      this.signature = signature;
      this.select.previousElementSibling.textContent = t("Ladestand mit Prognose", "Charge level with forecast");
      this.titleInput.previousElementSibling.textContent = t("Titel", "Title");
      this.titleInput.placeholder = t("Optional", "Optional");
      const empty = new Option(options.length
        ? t("Prognosesensor auswählen", "Choose a forecast sensor")
        : t("Keine Batterieprognose verfügbar", "No battery forecast available"), "");
      empty.disabled = true;
      this.select.replaceChildren(empty, ...options.map(([id, name]) =>
        new Option(name === id ? id : name + " · " + id, id)));
      this.select.value = this.config?.entity || "";
      if (this.select.selectedIndex < 0) this.select.selectedIndex = 0;
    }
  }

  class ForecastCard extends HTMLElement {
    static getStubConfig(hass) {
      return defaults(hass);
    }
    static getConfigElement() {
      return document.createElement(editorTag);
    }
    getGridOptions() {
      return { columns: 12, min_columns: 6, rows: "auto" };
    }
    getCardSize() {
      return 8;
    }
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      // Establish the block width before draw() checks visibility.
      this.shadowRoot.innerHTML = "<style>:host{display:block}</style>";
      this.resize = new ResizeObserver(() => this.draw());
    }
    connectedCallback() {
      this.resize.observe(this);
      this.draw();
    }
    disconnectedCallback() {
      this.resize.disconnect();
      clearTimeout(this.expiry);
    }
    setConfig(config) {
      if (typeof config?.entity !== "string" || !sensorId.test(config.entity)) {
        throw new Error(localeDE() ? "Prognosesensor auswählen" : "Choose the forecast sensor");
      }
      this.config = { ...config };
      this.range = undefined;
      this.draw();
    }
    set hass(hass) {
      const next = [
        hass.locale?.language,
        hass.locale?.time_zone,
        hass.config?.time_zone,
        hass.themes?.darkMode,
        Math.floor(Date.now() / 60000),
        hass.states[this.config?.entity],
      ];
      this._hass = hass;
      if (next.some((value, i) => value !== this.inputs?.[i])) {
        this.inputs = next;
        this.draw();
      }
    }
    draw() {
      const hass = this._hass,
        config = this.config;
      if (!hass || !config || !this.isConnected || !this.clientWidth) return;
      const root = this.shadowRoot;
      const focused = root.activeElement?.dataset.focus;
      const lang = hass.locale?.language || hass.language || navigator.language;
      const t = (de, en) => (lang.startsWith("de") ? de : en);
      const zone = hass.locale?.time_zone === "local" ? undefined : hass.config?.time_zone;
      const timeFormat = {
        timeZone: zone,
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      };
      const entity = hass.states[config.entity],
        attrs = entity?.attributes || {};
      const rows = points(entity);
      if (rows.length && rows.at(-1)[0] - rows[0][0] < 60000) timeFormat.second = "2-digit";
      const clock = new Intl.DateTimeFormat(lang, timeFormat);
      const day = new Intl.DateTimeFormat(lang, { timeZone: zone, weekday: "short" });
      const calendar = new Intl.DateTimeFormat("sv-SE", {
        timeZone: zone,
        year: "numeric",
        month: "2-digit",
        day: "2-digit",
      });
      const now = Date.now();
      const when = (time) =>
        !Number.isFinite(time)
          ? "—"
          : (calendar.format(time) === calendar.format(now) ? "" : day.format(time) + " ") +
            clock.format(time);
      const number = (value, digits = 1) =>
        valid(value) ? Number(value).toLocaleString(lang, { maximumFractionDigits: digits }) : "—";
      const stat = (
        title,
        value,
        unit = "",
      ) => `<div class="stat"><span class="label">${html(title)}</span>
        <strong>${html(value)}${value !== "—" && unit ? ` <small>${html(unit)}</small>` : ""}</strong></div>`;
      const model = describe({ attrs, entity, rows, t, when, number, now, stat });
      const { title, status, warning, icon, unit, value, footer, note, legend, colors } = model;
      const available = rows.length > 1;
      clearTimeout(this.expiry);
      // Repaint even when the last estimate ends between two HA events.
      if (available && rows.at(-1)[0] > now) {
        this.expiry = setTimeout(() => this.draw(), Math.min(7 * 24 * HOUR, rows.at(-1)[0] - now + 1));
      }
      const duration = available ? (rows.at(-1)[0] - rows[0][0]) / HOUR : 0;
      const ranges = model.ranges.filter((h) => h < duration - 0.25);
      ranges.push(duration);
      const selected = Math.min(this.range || model.initial, duration);
      const hours = ranges.find((h) => h >= selected - 0.01) || duration;
      const message = entity && offline(entity)
        ? t(
            "Warte auf Messwerte für die Batterieprognose.",
            "Waiting for battery forecast readings.",
          )
        : t(
            "Wähle den Ladestand mit Prognose in % aus Battery Forecast.",
            "Select the charge level with forecast in % from Battery Forecast.",
          );
      root.innerHTML = `<style>${css}${colors}</style>
        <ha-card class="${hass.themes?.darkMode ? "dark" : ""} ${!available || warning ? "warning" : ""}">
          <button class="head" data-focus="details" aria-label="${html(t("Mehr Infos", "More info"))}">
            <span class="icon">${icon}</span>
            <span class="title"><span class="name">${html(config.name || title)}</span>
              <span class="sub">${html(available ? status : t("Nicht verfügbar", "Unavailable"))}</span>
            </span>
            <svg class="more" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="m9 6 6 6-6 6"/></svg>
          </button>
          ${
            available
              ? `<div class="reading"><div class="value">${html(value)}<small>${unit}</small></div>
            ${
              ranges.length < 2
                ? ""
                : `<div class="switcher" role="group" aria-label="${t("Zeitraum", "Time range")}">
              ${ranges.map((h, i) => `<button data-focus="h${i}" aria-pressed="${h === hours}">${h % 1 === 0 && h <= 48 ? h + " h" : t("Alles", "All")}</button>`).join("")}</div>`
            }
          </div><div class="plot" role="slider" data-focus="chart" tabindex="0" aria-label="${html(title)}" aria-valuemin="0"></div>
          <div class="key">${legend}</div><div class="foot">${footer}</div>${note || ""}`
              : `<div class="empty">${message}</div>`
          }
        </ha-card>`;
      root.querySelector(".head").onclick = () =>
        this.dispatchEvent(
          new CustomEvent("hass-more-info", {
            detail: { entityId: config.entity },
            bubbles: true,
            composed: true,
          }),
        );
      root.querySelectorAll(".switcher button").forEach(
        (el, i) =>
          (el.onclick = () => {
            this.range = i === ranges.length - 1 ? Infinity : ranges[i];
            this.draw();
          }),
      );
      if (available) this.chart(model, hours, number, when, clock, day);
      if (focused) root.querySelector(`[data-focus="${focused}"]`)?.focus({ preventScroll: true });
    }

    chart(model, hours, number, when, clock, day) {
      const plot = this.shadowRoot.querySelector(".plot");
      const { rows, unit, minimum, maximum } = model;
      const start = rows[0][0],
        end = start + HOUR * hours;
      const visible = rows.filter((r) => r[0] <= end);
      // A battery estimate can start mid-slot. Interpolate only inside its curve.
      const tail = visible.at(-1),
        next = rows[visible.length];
      if (tail[0] < end && next) {
        const part = (end - tail[0]) / (next[0] - tail[0]);
        visible.push([end, tail[1] + part * (next[1] - tail[1])]);
      }
      const width = Math.max(100, plot.clientWidth),
        height = plot.clientHeight;
      const last = width - 37,
        top = 11,
        bottom = height - 25;
      const max = 100;
      const x = (time) => 5 + ((time - start) / (end - start)) * (last - 5);
      const y = (n) => bottom - (n / max) * (bottom - top);
      const line = visible.map(([time, value], i) =>
        `${i ? "L" : "M"}${x(time).toFixed(1)} ${y(value).toFixed(1)}`).join("");
      const ticks = hours < 0.1 ? 1 : width < 260 ? 2 : width < 330 || (hours > 24 && width < 380) ? 3 : 4;
      const extras = [];
      if (maximum < 100)
        extras.push(`<line x1="5" x2="${last}" y1="${y(maximum)}" y2="${y(maximum)}"
        stroke="var(--limit)" stroke-width="1.5" stroke-dasharray="5 4"/>`);
      if (minimum > 0)
        extras.push(`<line x1="5" x2="${last}" y1="${y(minimum)}" y2="${y(minimum)}"
        stroke="var(--reference)" stroke-width="1.5" stroke-dasharray="4 4"/>`);
      plot.innerHTML = `<svg aria-hidden="true">
        <defs><linearGradient id="wash" x1="0" x2="0" y1="0" y2="1">
          <stop stop-color="var(--accent)" stop-opacity=".33"/><stop offset="1" stop-color="var(--accent)" stop-opacity=".025"/>
        </linearGradient></defs>
        ${[0, 0.25, 0.5, 0.75, 1]
          .map(
            (f) => `<path class="axis" d="M5 ${y(max * f)}H${last}"/>
          <text x="${width}" text-anchor="end" y="${y(max * f) + 4}">${number(max * f, 2)}</text>`,
          )
          .join("")}
        ${Array.from({ length: ticks + 1 }, (_, i) => {
          const time = start + ((end - start) * i) / ticks;
          const label = hours > 48 ? day.format(time) : hours > 24 ? when(time) : clock.format(time);
          return `<text x="${i ? (i === ticks && hours > 24 ? width : x(time)) : 0}" y="${height - 3}" text-anchor="${i ? (i === ticks && hours > 24 ? "end" : "middle") : "start"}">${label}</text>`;
        }).join("")}
        <path d="${line}L${x(visible.at(-1)[0])} ${bottom}L5 ${bottom}Z" fill="url(#wash)"/>
        ${extras.join("")}
        <path class="line" d="${line}"/>
        <circle cx="5" cy="${y(visible[0][1])}" r="4.5" stroke="var(--surface)" stroke-width="2" fill="var(--accent)"/>
        <g class="guide"><path d="M0 ${top}V${bottom}" stroke="currentColor" opacity=".4" stroke-dasharray="3 3"/>
          <circle r="5" fill="var(--accent)" stroke="var(--surface)" stroke-width="2"/></g>
        </svg><div class="tip"></div>`;
      const tip = plot.querySelector(".tip"),
        guide = plot.querySelector(".guide");
      let index = 0;
      plot.setAttribute("aria-valuemax", visible.length - 1);
      const show = (i, active = true) => {
        index = Math.max(0, Math.min(visible.length - 1, i));
        const row = visible[index];
        const description = `${when(row[0])} · ${number(row[1], 2)} ${unit}`;
        plot.setAttribute("aria-valuenow", index);
        plot.setAttribute("aria-valuetext", description);
        if (!active) return;
        const left = x(row[0]);
        tip.textContent = description;
        tip.style.display = guide.style.display = "block";
        tip.style.left = Math.max(0, Math.min(left + 9, width - tip.offsetWidth)) + "px";
        if (left > width * 0.55) tip.style.left = Math.max(0, left - tip.offsetWidth - 9) + "px";
        guide.setAttribute("transform", `translate(${left},0)`);
        guide.querySelector("circle").setAttribute("cy", y(row[1]));
      };
      const hide = () => {
        tip.style.display = guide.style.display = "none";
      };
      const seek = (event) => {
        const relative = (event.clientX - plot.getBoundingClientRect().left - 5) / (last - 5);
        const time = start + (end - start) * relative;
        show(
          visible.reduce(
            (best, row, i) => (Math.abs(row[0] - time) < Math.abs(visible[best][0] - time) ? i : best),
            0,
          ),
        );
      };
      plot.onpointermove = plot.onpointerdown = seek;
      plot.onpointerleave = plot.onpointercancel = plot.onblur = hide;
      plot.onfocus = () => show(index);
      plot.onkeydown = (event) => {
        const next = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: visible.length - 1 };
        if (event.key === "Escape") hide();
        if (Object.hasOwn(next, event.key)) {
          event.preventDefault();
          show(next[event.key]);
        }
      };
      show(0, false);
    }
  }
  if (!customElements.get(editorTag)) customElements.define(editorTag, ForecastEditor);
  if (!customElements.get(tag)) {
    customElements.define(tag, ForecastCard);
    window.customCards = window.customCards || [];
    window.customCards.push({ type: tag, name: cardName, description: cardDescription, preview: true });
  }
})();
