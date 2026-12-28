/** Battery SoC Forecast · standalone dashboard card. No network or device actions. */
(() => {
  const tag = "battery-soc-forecast-card";
  const cardName = "Battery SoC Forecast";
  const cardDescription = document.documentElement.lang.startsWith("de")
    ? "Ladestand, Reserve und voraussichtliche Ladezeiten."
    : "State of charge, reserve and forecast times.";
  const optional = [];
  const labels = { entity: ["Ladestand mit Prognose", "State of charge with forecast"] };
  function defaults(hass) {
    return {
      entity:
        Object.values(hass.states).find(
          (s) =>
            s.entity_id.startsWith("sensor.") &&
            s.attributes.forecast &&
            s.attributes.min_soc_limit !== undefined,
        )?.entity_id || "sensor.battery_soc_forecast",
    };
  }
  function describe({ attrs, entity, t, when, number, now, stat }) {
    const rows = points(attrs.forecast);
    if (rows.at(-1)?.[0] <= now) rows.length = 0;
    const minimum = Number(attrs.min_soc_limit);
    const modes = {
      advanced: t("PV und Verbrauch", "Solar and load"),
      linear: t("Linear", "Linear"),
      full: t("Voll", "Full"),
      idle: t("Ruhezustand", "Idle"),
      empty: t("Reserve erreicht", "At reserve"),
    };
    const warnings = {
      linear_fallback: t("Ersatzprognose", "Fallback"),
      partial: t("Verkürzt", "Partial"),
    };
    const warning = warnings[attrs.status];
    const reason = {
      pv_cached: t("PV gespeichert", "Cached PV"),
      pv_partial: t("PV verkürzt", "Partial PV"),
      invalid_load: t("Verbrauch fehlt", "Load missing"),
      pv_gap: t("PV-Lücke", "PV gap"),
      invalid_pv: t("PV ungültig", "Invalid PV"),
      pv_expired: t("PV abgelaufen", "Expired PV"),
      pv_unavailable: t("PV fehlt", "PV missing"),
    }[attrs.reason];
    const mode = modes[attrs.mode_key] || t("Prognose", "Forecast");
    const status = [
      warning || mode,
      reason || (!warning ? when(Date.parse(attrs.generated_at)) : mode),
    ].join(" · ");
    const event = (stamp) => {
      const time = Date.parse(stamp);
      return time <= now && time >= rows[0]?.[0] ? t("Jetzt", "Now") : when(time);
    };
    return {
      title: t("Batteriespeicher", "Battery storage"),
      unit: "%",
      value: number(entity?.state),
      status,
      warning: warning || reason,
      rows,
      minimum,
      scale: () => 100,
      ranges: rows.length && rows.at(-1)[0] - rows[0][0] > 24 * HOUR ? [12, 24] : [6, 12],
      initial: 24,
      legend:
        `<span><i></i>${t("Ladestand", "Charge level")}</span>` +
        (minimum > 0
          ? `<span><i class="dashed"></i>${t("Reserve", "Reserve")} ${number(minimum)} %</span>`
          : ""),
      footer:
        stat(
          Number(attrs.max_soc_limit) < 100 ? t("Ladelimit", "Charge limit") : t("Voll um", "Full at"),
          event(attrs.full_at_iso),
        ) +
        stat(t("Reserve um", "Reserve at"), event(attrs.empty_at_iso)) +
        stat(t("Am Ende", "End level"), number(attrs.forecast_end_soc), "%"),
      note: rows.length
        ? `<div class="hint"><span>${t("Prognose bis", "Forecast until")}</span><span>${html(when(rows.at(-1)[0]))}</span></div>`
        : "",
      tooltip: () => "",
      colors: `ha-card {--accent:#159e83;--ink:#0b8069;--reference:#8394a6}
        ha-card.dark {--accent:#48d5b1;--ink:#5fe0bc;--reference:#9eb0c4}`,
      icon: `<svg viewBox="0 0 28 28" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round">
        <rect x="2.5" y="7" width="21" height="14" rx="3.1"/><path d="M26 12.4v3.2"/>
        <path d="M14.4 9.1 9 15h3.5l-.8 4 5.3-6h-3.4z" stroke-width=".8" fill="currentColor" stroke-linejoin="round"/></svg>`,
    };
  }
  const HOUR = 3600000;
  const valid = (value) => value !== null && value !== "" && Number.isFinite(Number(value));
  const html = (text) =>
    String(text ?? "").replace(
      /[&<>"']/g,
      (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char],
    );
  const localeDE = () => (document.documentElement.lang || navigator.language).startsWith("de");
  function points(rows, divisor = 1) {
    if (!Array.isArray(rows)) return [];
    const result = [];
    for (const row of rows) {
      if (!Array.isArray(row) || !valid(row[1])) return [];
      const stamp = Date.parse(row[0]);
      if (!Number.isFinite(stamp) || stamp <= result.at(-1)?.[0]) return [];
      result.push([stamp, Number(row[1]) / divisor]);
    }
    return result;
  }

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
    .name,.sub,.hint span,.label,.stat strong {overflow:hidden;white-space:nowrap;text-overflow:ellipsis;max-width:100%}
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
    .foot {align-items:stretch;border-top:1px solid var(--soft);padding-top:15px;gap:5px}
    .stat {min-width:0;text-align:start}
    .stat strong,.label {display:block}
    .stat strong {font-size:clamp(15px,4cqw,19px);font-weight:570;letter-spacing:-.3px;margin-top:3px}
    .stat small {font-size:12px;font-weight:450;color:var(--muted);letter-spacing:0}
    .hint {gap:10px;color:inherit;font-size:12px;margin:14px 0 -4px;padding-top:12px;border-top:1px solid var(--soft)}
    .hint span:last-child {color:var(--muted);flex-shrink:0;max-width:55%}
    .empty {display:grid;place-content:center;min-height:160px;color:var(--muted);padding:0 12px;text-align:center}
    @container (max-width:365px) {
      ha-card {padding:15px}
      .switcher button {min-width:39px;padding:8px 6px}
      .key {gap:9px;font-size:11px}
      .label {font-size:11px}
      .value small {font-size:16px}
    }
    @container (max-width:288px) {
      .reading,.foot {flex-wrap:wrap;gap:12px}
      .stat {min-width:40%}
      .key {margin-bottom:12px}
    }
  `;

  class ForecastCard extends HTMLElement {
    static getStubConfig(hass) {
      return defaults(hass);
    }
    static getConfigForm() {
      return {
        schema: [
          { name: "entity", required: true, selector: { entity: { domain: "sensor" } } },
          ...optional.map((name) => ({ name, selector: { entity: { domain: "sensor" } } })),
          { name: "name", selector: { text: {} } },
        ],
        computeLabel: ({ name }) => labels[name]?.[localeDE() ? 0 : 1],
      };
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
      this.resize = new ResizeObserver(() => this.draw());
    }
    connectedCallback() {
      this.resize.observe(this);
      this.draw();
    }
    disconnectedCallback() {
      this.resize.disconnect();
    }
    setConfig(config) {
      if (!/^sensor\.[a-z0-9_]+$/.test(config.entity || "")) {
        throw new Error(localeDE() ? "Prognosesensor auswählen" : "Choose the forecast sensor");
      }
      this.config = { ...config };
      this.range = undefined;
      this.draw();
    }
    set hass(hass) {
      const keys = ["entity", ...optional];
      const next = [
        hass.locale?.language,
        hass.locale?.time_zone,
        hass.config?.time_zone,
        hass.themes?.darkMode,
        Math.floor(Date.now() / 60000),
        ...keys.map((k) => hass.states[this.config?.[k]]),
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
      const clock = new Intl.DateTimeFormat(lang, {
        timeZone: zone,
        hour: "2-digit",
        minute: "2-digit",
        hourCycle: "h23",
      });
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
      const entity = hass.states[config.entity],
        attrs = entity?.attributes || {};
      const model = describe({ attrs, entity, hass, config, t, when, number, now, stat, calendar });
      const { title, rows, status, warning, icon, unit, value, footer, note, legend, colors } = model;
      const available = rows.length > 1 && valid(entity?.state);
      const duration = available ? (rows.at(-1)[0] - rows[0][0]) / HOUR : 0;
      const ranges = model.ranges.filter((h) => h < duration - 0.25);
      ranges.push(duration);
      const selected = Math.min(this.range || model.initial, duration);
      const hours = ranges.find((h) => h >= selected - 0.01) || duration;
      const message = entity
        ? t(
            "Noch keine gültige Prognose. Prüfe die Datenquellen.",
            "No valid forecast yet. Check the inputs.",
          )
        : t(
            "Bitte den Prognosesensor in der Karte auswählen.",
            "Select a forecast sensor in the card settings.",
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
      if (available) this.chart(model, hours, number, when, clock, day, t);
      if (focused) root.querySelector(`[data-focus="${focused}"]`)?.focus({ preventScroll: true });
    }

    chart(model, hours, number, when, clock, day, t) {
      const plot = this.shadowRoot.querySelector(".plot");
      const { rows, reference, unit, minimum, tooltip } = model;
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
      const max = model.scale(visible);
      const x = (time) => 5 + ((time - start) / (end - start)) * (last - 5);
      const y = (n) => bottom - (n / max) * (bottom - top);
      const coords = (r, k) => `${x(r[0]).toFixed(1)} ${y(r[k]).toFixed(1)}`;
      const curve = (k) => visible.map((r, i) => (i ? "L" : "M") + coords(r, k)).join("");
      const line = curve(1);
      const ticks = width < 330 || (hours > 24 && width < 380) ? 3 : 4;
      const extras = [];
      if (reference)
        extras.push(
          `<path d="${curve(2)}" fill="none" stroke="var(--reference)" stroke-width="1.7" stroke-dasharray="4 4"/>`,
        );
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
          return `<text x="${i ? (i === ticks && hours > 24 ? width : x(time)) : 0}" y="${height - 3}" text-anchor="${i ? (i === ticks && hours > 24 ? "end" : "middle") : "start"}">${i === 0 ? t("Jetzt", "Now") : hours > 48 ? day.format(time) : hours > 24 ? when(time) : clock.format(time)}</text>`;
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
        const detail = tooltip(row);
        plot.setAttribute("aria-valuenow", index);
        plot.setAttribute("aria-valuetext", description + (detail ? " · " + detail : ""));
        if (!active) return;
        const left = x(row[0]);
        tip.innerHTML = html(description) + (detail ? "<br>" + html(detail) : "");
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
  if (!customElements.get(tag)) {
    customElements.define(tag, ForecastCard);
    window.customCards = window.customCards || [];
    window.customCards.push({ type: tag, name: cardName, description: cardDescription, preview: true });
  }
})();
