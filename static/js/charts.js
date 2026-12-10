/* Lightweight responsive SVG charting helpers (zero external CDN dependency) */

export function renderLineChart(container, series, options = {}) {
  if (!container) return;
  const points = (series || []).filter((d) => d.value !== null && d.value !== undefined);
  if (!points.length) {
    container.innerHTML = `<div class="empty-state">${options.emptyText || "No measurements available for this range."}</div>`;
    return;
  }

  const w = 640;
  const h = 210;
  const pad = { top: 18, right: 16, bottom: 28, left: 48 };
  const plotW = w - pad.left - pad.right;
  const plotH = h - pad.top - pad.bottom;

  const values = points.map((p) => Number(p.value));
  const minVal = options.minZero ? 0 : Math.min(...values);
  let maxVal = Math.max(...values);
  if (maxVal === minVal) maxVal = minVal + 1;

  const color = options.color || "#65e4ed";
  const unit = options.unit || "";

  const coords = points.map((p, i) => {
    const x = pad.left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
    const y = pad.top + plotH - ((Number(p.value) - minVal) / (maxVal - minVal)) * plotH;
    return { x, y, label: p.label, value: Number(p.value) };
  });

  const pathD = coords.map((c, i) => `${i === 0 ? "M" : "L"}${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const areaD = `${pathD} L${coords[coords.length - 1].x.toFixed(1)},${(pad.top + plotH).toFixed(1)} L${coords[0].x.toFixed(1)},${(pad.top + plotH).toFixed(1)} Z`;

  const circles = coords
    .map(
      (c) =>
        `<circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="3.2" fill="${color}"><title>${c.label}: ${c.value}${unit}</title></circle>`
    )
    .join("");

  container.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="${options.title || "Line chart"}">
      <line x1="${pad.left}" y1="${pad.top}" x2="${pad.left}" y2="${pad.top + plotH}" stroke="#294154"/>
      <line x1="${pad.left}" y1="${pad.top + plotH}" x2="${w - pad.right}" y2="${pad.top + plotH}" stroke="#294154"/>
      <text x="4" y="${pad.top + 8}" fill="#92a8bd" font-size="11">${maxVal.toFixed(1)}${unit}</text>
      <text x="4" y="${pad.top + plotH}" fill="#92a8bd" font-size="11">${minVal.toFixed(1)}${unit}</text>
      <path d="${areaD}" fill="${color}" fill-opacity="0.12"/>
      <path d="${pathD}" fill="none" stroke="${color}" stroke-width="2.2"/>
      ${circles}
    </svg>
  `;
}

export function renderBarChart(container, items, options = {}) {
  if (!container) return;
  const list = items || [];
  if (!list.length) {
    container.innerHTML = `<div class="empty-state">${options.emptyText || "No distribution data available."}</div>`;
    return;
  }

  const maxVal = Math.max(1, ...list.map((i) => Number(i.value || 0)));
  const unit = options.unit || "";
  container.innerHTML = list
    .map((item) => {
      const val = item.value === null || item.value === undefined ? null : Number(item.value);
      const pct = val === null ? 0 : Math.max(2, (val / maxVal) * 100);
      const barColor = item.color || "#65e4ed";
      return `
        <div style="margin-bottom:10px" title="${item.label}: ${val === null ? "Unavailable" : val + unit}">
          <div style="display:flex;justify-content:space-between;font-size:12px;margin-bottom:3px">
            <span class="mono">${item.label}</span>
            <span class="mono">${val === null ? "—" : `${val}${unit}`}</span>
          </div>
          <div style="background:#0b1a2b;border-radius:4px;height:9px;overflow:hidden">
            <div style="width:${pct.toFixed(1)}%;height:100%;background:${barColor}"></div>
          </div>
        </div>
      `;
    })
    .join("");
}
