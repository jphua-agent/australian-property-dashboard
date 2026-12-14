/* Australian Suburb Property Price Tracker — Interactive Dashboard */

const SERIES_PALETTE = [
  "#1e4d6b", // Harbour Slate
  "#2b6a4a", // Eucalyptus Green
  "#b55734", // Terracotta Sandstone
  "#8c5a18", // Ochre Gold
  "#5a486e", // Muted Plum
];

const STATE_COLORS = {
  NSW: "#1e4d6b",
  VIC: "#2b6a4a",
  SA: "#b55734",
};

const DEFAULT_COMPARE = [
  { st: "NSW", s: "Bondi Beach" },
  { st: "VIC", s: "Abbotsford" },
  { st: "SA", s: "North Adelaide" },
];

const state = {
  raw: null,
  filterState: "ALL",
  filterType: "house",
  filterGran: "annual",
  searchQuery: "",
  preset: "all",
  sortKey: "lm",
  sortDir: "desc",
  chartMode: "price", // "price" | "indexed"
  showBenchmark: true,
  comparedKeys: [], // array of "STATE|Suburb"
  page: 1,
  pageSize: 50,
  chart: null,
};

// Formatters
function fmtAUD(n) {
  if (n == null || Number.isNaN(n)) return "—";
  if (n >= 1_000_000) {
    return "$" + (n / 1_000_000).toFixed(2) + "M";
  }
  return "$" + Math.round(n).toLocaleString("en-AU");
}

function fmtAUDExact(n) {
  if (n == null || Number.isNaN(n)) return "—";
  return "$" + Math.round(n).toLocaleString("en-AU");
}

function fmtPct(v) {
  if (v == null || Number.isNaN(v)) return "—";
  const sign = v > 0 ? "+" : "";
  return `${sign}${v.toFixed(1)}%`;
}

function fmtInt(n) {
  if (n == null || Number.isNaN(n)) return "—";
  return Math.round(n).toLocaleString("en-AU");
}

function periodSortKey(p) {
  if (p.includes("-Q")) {
    const [yr, q] = p.split("-Q");
    return Number(yr) * 10 + Number(q);
  }
  return Number(p) * 10;
}

function makeKey(st, suburb) {
  return `${st}|${suburb}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// Compute filtered suburb list for current state/type/granularity/search/preset
function getActiveUniverse() {
  if (!state.raw) return [];
  return state.raw.series.filter((item) => {
    if (item.t !== state.filterType) return false;
    if (item.g !== state.filterGran) return false;
    if (state.filterState !== "ALL" && item.st !== state.filterState) return false;
    return true;
  });
}

function getFilteredRows() {
  let rows = getActiveUniverse();

  const q = state.searchQuery.trim().toLowerCase();
  if (q) {
    rows = rows.filter(
      (r) =>
        r.s.toLowerCase().includes(q) ||
        (r.pc && r.pc.includes(q)) ||
        (r.lga && r.lga.toLowerCase().includes(q))
    );
  }

  // Apply quick preset filters
  if (state.preset === "top_yoy") {
    rows = rows.filter((r) => r.yoy != null && (r.ls == null || r.ls >= 10));
  } else if (state.preset === "top_cagr") {
    rows = rows.filter((r) => r.cagr != null && (r.ls == null || r.ls >= 10));
  } else if (state.preset === "affordable") {
    rows = rows.filter((r) => r.ls == null || r.ls >= 5);
  } else if (state.preset === "volume") {
    rows = rows.filter((r) => r.ls != null && r.ls > 0);
  }

  // Sort
  const key = state.sortKey;
  const dir = state.sortDir === "asc" ? 1 : -1;
  rows.sort((a, b) => {
    const av = a[key];
    const bv = b[key];
    if (av == null && bv == null) return 0;
    if (av == null) return 1;
    if (bv == null) return -1;
    if (typeof av === "string") return av.localeCompare(bv) * dir;
    return (av - bv) * dir;
  });

  return rows;
}

function medianOf(nums) {
  if (!nums.length) return null;
  const sorted = [...nums].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

function renderCoverageNotice() {
  const notice = document.getElementById("coverage-notice");
  const msgs = [];

  if (state.filterGran === "quarterly") {
    if (state.filterState === "VIC") {
      msgs.push(
        "Valuer-General Victoria publishes free open suburb time series on an annual basis only. Switch to Annual granularity to view Victorian suburbs."
      );
    } else if (state.filterState === "ALL") {
      msgs.push(
        "Quarterly view includes NSW (Valuer General PSI) and Metropolitan Adelaide SA (Data.SA). Victoria publishes free open suburb series annually."
      );
    }
  }

  if (state.filterType !== "house") {
    if (state.filterState === "SA") {
      msgs.push(
        "South Australia's free Valuer-General dataset (Data.SA) covers metropolitan Adelaide houses only — units and vacant land are not published in this open series."
      );
    } else if (state.filterState === "ALL") {
      msgs.push(
        `Showing ${state.filterType === "unit" ? "Units" : "Vacant Land"} for NSW and VIC (SA open data publishes houses only).`
      );
    }
  }

  if (state.filterGran === "annual" && (state.filterState === "SA" || state.filterState === "ALL") && state.filterType === "house") {
    msgs.push(
      "Note: SA annual values are sales-weighted rollups derived from official quarterly Data.SA releases; switch to Quarterly for native SA quarters through 2026-Q3."
    );
  }

  if (msgs.length) {
    notice.textContent = msgs.join(" ");
    notice.classList.remove("hidden");
  } else {
    notice.classList.add("hidden");
  }
}

function renderKPIs(universe) {
  const typicalEl = document.getElementById("kpi-typical-median");
  const typicalSubEl = document.getElementById("kpi-typical-sub");
  const yoyEl = document.getElementById("kpi-median-yoy");
  const yoySubEl = document.getElementById("kpi-yoy-sub");
  const moverEl = document.getElementById("kpi-top-mover");
  const moverSubEl = document.getElementById("kpi-top-mover-sub");
  const countEl = document.getElementById("kpi-suburb-count");
  const rangeEl = document.getElementById("kpi-period-range");

  if (!universe.length) {
    typicalEl.textContent = "—";
    typicalSubEl.textContent = "No data for this filter combination";
    yoyEl.textContent = "—";
    yoyEl.className = "kpi-value mono";
    yoySubEl.textContent = "—";
    moverEl.textContent = "—";
    moverSubEl.textContent = "—";
    countEl.textContent = "0";
    rangeEl.textContent = "—";
    return;
  }

  const medians = universe.map((r) => r.lm);
  const typical = medianOf(medians);
  typicalEl.textContent = fmtAUD(typical);
  const typeLabel =
    state.filterType === "house" ? "houses" : state.filterType === "unit" ? "units" : "vacant land";
  typicalSubEl.textContent = `Median suburb price (${typeLabel})`;

  const yoys = universe.map((r) => r.yoy).filter((v) => v != null);
  const medYoy = medianOf(yoys);
  yoyEl.textContent = fmtPct(medYoy);
  yoyEl.className =
    "kpi-value mono " + (medYoy == null ? "" : medYoy >= 0 ? "delta-pos" : "delta-neg");
  yoySubEl.textContent = `${yoys.length.toLocaleString("en-AU")} suburbs with YoY history`;

  // Top mover with liquidity guard (>= 15 sales if sales count known, or >= 5 pts)
  const liquid = universe.filter(
    (r) => r.yoy != null && (r.ls == null ? r.pts.length >= 5 : r.ls >= 15)
  );
  const best = (liquid.length ? liquid : universe.filter((r) => r.yoy != null)).sort(
    (a, b) => b.yoy - a.yoy
  )[0];
  if (best) {
    moverEl.textContent = `${best.s} (${best.st})`;
    moverSubEl.textContent = `${fmtPct(best.yoy)} YoY · ${fmtAUD(best.lm)}`;
  } else {
    moverEl.textContent = "—";
    moverSubEl.textContent = "—";
  }

  countEl.textContent = universe.length.toLocaleString("en-AU");

  let minP = null;
  let maxP = null;
  for (const r of universe) {
    const first = r.pts[0][0];
    const last = r.pts[r.pts.length - 1][0];
    if (!minP || periodSortKey(first) < periodSortKey(minP)) minP = first;
    if (!maxP || periodSortKey(last) > periodSortKey(maxP)) maxP = last;
  }
  rangeEl.textContent = minP && maxP ? `Coverage: ${minP} to ${maxP}` : "—";
}

function buildSparklineSVG(pts) {
  if (!pts || pts.length < 2) return "";
  const vals = pts.map((p) => p[1]);
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const w = 96;
  const h = 26;
  const pad = 2;

  const coords = vals.map((v, i) => {
    const x = pad + (i / (vals.length - 1)) * (w - pad * 2);
    const y = h - pad - ((v - min) / span) * (h - pad * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });

  const rising = vals[vals.length - 1] >= vals[0];
  const stroke = rising ? "#1d6b42" : "#b5382a";

  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" aria-hidden="true">
    <polyline fill="none" stroke="${stroke}" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" points="${coords.join(" ")}" />
  </svg>`;
}

function getActiveComparedItems(universe) {
  const validMap = new Map(universe.map((r) => [makeKey(r.st, r.s), r]));

  if (state.comparedKeys.length === 0 && universe.length > 0) {
    for (const def of DEFAULT_COMPARE) {
      state.comparedKeys.push(makeKey(def.st, def.s));
    }
  }

  let activeKeys = state.comparedKeys.filter((k) => validMap.has(k));

  if (activeKeys.length === 0 && universe.length > 0) {
    const pickedStates = new Set();
    const sorted = [...universe].sort((a, b) => (b.ls || 0) - (a.ls || 0) || b.lm - a.lm);
    for (const r of sorted) {
      if (activeKeys.length >= 3) break;
      if (
        state.filterState === "ALL" &&
        pickedStates.has(r.st) &&
        sorted.some((x) => !pickedStates.has(x.st))
      ) {
        continue;
      }
      activeKeys.push(makeKey(r.st, r.s));
      pickedStates.add(r.st);
    }
  }

  return { validMap, activeKeys };
}

function renderCompareChips(validMap, activeKeys) {
  const container = document.getElementById("compare-chips");
  container.innerHTML = "";

  activeKeys.forEach((key, idx) => {
    const item = validMap.get(key);
    if (!item) return;
    const color = SERIES_PALETTE[idx % SERIES_PALETTE.length];
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.innerHTML = `
      <span class="chip-swatch" style="background:${color}"></span>
      <span>${escapeHtml(item.s)} <small style="color:var(--ink-muted)">${item.st}</small></span>
      <span class="mono" style="font-size:11.5px;color:var(--ink-secondary)">${fmtAUD(item.lm)}</span>
      <button class="chip-remove" type="button" aria-label="Remove ${escapeHtml(item.s)}" data-key="${escapeHtml(key)}">&times;</button>
    `;
    container.appendChild(chip);
  });

  container.querySelectorAll(".chip-remove").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.key;
      state.comparedKeys = state.comparedKeys.filter((x) => x !== k);
      renderAll();
    });
  });
}

function renderChart(universe, validMap, activeKeys) {
  const canvas = document.getElementById("price-chart");
  const titleEl = document.getElementById("chart-title");
  const subtitleEl = document.getElementById("chart-subtitle");

  const typeLabel =
    state.filterType === "house" ? "Houses" : state.filterType === "unit" ? "Units" : "Vacant Land";
  const granLabel = state.filterGran === "annual" ? "Annual" : "Quarterly";
  titleEl.textContent = `${granLabel} Median ${typeLabel} Sale Price`;

  const selectedItems = activeKeys.map((k) => validMap.get(k)).filter(Boolean);

  if (!selectedItems.length) {
    subtitleEl.textContent = "No suburbs available for this filter combination.";
    if (state.chart) {
      state.chart.destroy();
      state.chart = null;
    }
    return;
  }

  subtitleEl.textContent =
    state.chartMode === "indexed"
      ? "Indexed to 100 at each suburb's first visible period to compare relative percentage growth."
      : "Settled median sale prices (AUD). Click any suburb in the explorer below to toggle comparison (max 5).";

  // Build union of periods across selected suburbs (and benchmarks if enabled)
  const periodSet = new Set();
  selectedItems.forEach((item) => item.pts.forEach((pt) => periodSet.add(pt[0])));

  const benchStates =
    state.filterState !== "ALL"
      ? [state.filterState]
      : [...new Set(selectedItems.map((i) => i.st))];

  const benchmarkSeriesList = [];
  if (state.showBenchmark && state.raw.benchmarks) {
    for (const st of benchStates) {
      const pts = state.raw.benchmarks?.[st]?.[state.filterType]?.[state.filterGran];
      if (pts && pts.length) {
        benchmarkSeriesList.push({ st, pts });
      }
    }
  }

  const periods = [...periodSet].sort((a, b) => periodSortKey(a) - periodSortKey(b));

  const datasets = selectedItems.map((item, idx) => {
    const color = SERIES_PALETTE[idx % SERIES_PALETTE.length];
    const byPeriod = new Map(item.pts.map((pt) => [pt[0], pt]));
    let baseVal = null;
    const data = periods.map((p) => {
      const rec = byPeriod.get(p);
      if (!rec) return null;
      const val = rec[1];
      if (state.chartMode === "indexed") {
        if (baseVal == null) baseVal = val;
        return Number(((val / baseVal) * 100).toFixed(1));
      }
      return val;
    });

    return {
      label: `${item.s} (${item.st})`,
      data,
      borderColor: color,
      backgroundColor: color,
      borderWidth: 2.4,
      pointRadius: periods.length > 20 ? 2 : 3.5,
      pointHoverRadius: 5.5,
      tension: 0.2,
      spanGaps: true,
      _rawByPeriod: byPeriod,
      _suburbItem: item,
    };
  });

  // Add subtle dashed benchmark line(s)
  benchmarkSeriesList.forEach(({ st, pts }) => {
    const byPeriod = new Map(pts.map((x) => [x.p, x]));
    let baseVal = null;
    const data = periods.map((p) => {
      const rec = byPeriod.get(p);
      if (!rec) return null;
      if (state.chartMode === "indexed") {
        if (baseVal == null) baseVal = rec.m;
        return Number(((rec.m / baseVal) * 100).toFixed(1));
      }
      return rec.m;
    });

    datasets.push({
      label: `${st} Median Benchmark`,
      data,
      borderColor: STATE_COLORS[st] || "#787d76",
      backgroundColor: "transparent",
      borderWidth: 1.5,
      borderDash: [5, 5],
      pointRadius: 0,
      pointHoverRadius: 3.5,
      tension: 0.2,
      spanGaps: true,
      _isBenchmark: true,
    });
  });

  if (state.chart) {
    state.chart.destroy();
  }

  state.chart = new Chart(canvas, {
    type: "line",
    data: {
      labels: periods,
      datasets,
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: {
        mode: "index",
        intersect: false,
      },
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            usePointStyle: true,
            pointStyle: "circle",
            boxWidth: 8,
            padding: 16,
            color: "#535852",
            font: {
              family: "'Plus Jakarta Sans', sans-serif",
              size: 12,
              weight: "600",
            },
          },
        },
        tooltip: {
          backgroundColor: "#181a18",
          titleColor: "#ffffff",
          bodyColor: "#e6e4de",
          padding: 12,
          cornerRadius: 8,
          titleFont: { family: "'JetBrains Mono', monospace", size: 12 },
          bodyFont: { family: "'Plus Jakarta Sans', sans-serif", size: 12.5 },
          callbacks: {
            label(ctx) {
              const ds = ctx.dataset;
              const val = ctx.parsed.y;
              if (val == null) return null;
              const period = periods[ctx.dataIndex];
              if (state.chartMode === "indexed") {
                const rawPt = ds._rawByPeriod?.get(period);
                const extra = rawPt ? ` (${fmtAUDExact(rawPt[1])})` : "";
                return ` ${ds.label}: ${val.toFixed(1)}${extra}`;
              }
              const rawPt = ds._rawByPeriod?.get(period);
              const salesTxt =
                rawPt && rawPt[2] != null ? ` · ${fmtInt(rawPt[2])} sales` : "";
              return ` ${ds.label}: ${fmtAUDExact(val)}${salesTxt}`;
            },
          },
        },
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: {
            color: "#787d76",
            maxRotation: 0,
            autoSkip: true,
            maxTicksLimit: 12,
            font: { family: "'JetBrains Mono', monospace", size: 11 },
          },
        },
        y: {
          grid: { color: "#ece9e2" },
          border: { display: false },
          ticks: {
            color: "#787d76",
            font: { family: "'JetBrains Mono', monospace", size: 11 },
            callback(value) {
              if (state.chartMode === "indexed") return value;
              return fmtAUD(value);
            },
          },
        },
      },
    },
  });
}

function renderTable(rows) {
  const tbody = document.getElementById("suburb-tbody");
  const summaryEl = document.getElementById("table-summary");
  const pageInfoEl = document.getElementById("pagination-info");
  const prevBtn = document.getElementById("btn-prev-page");
  const nextBtn = document.getElementById("btn-next-page");

  // Update header sort indicators
  document.querySelectorAll("#suburb-table thead th.sortable").forEach((th) => {
    th.classList.remove("sorted-asc", "sorted-desc");
    if (th.dataset.sort === state.sortKey) {
      th.classList.add(state.sortDir === "asc" ? "sorted-asc" : "sorted-desc");
    }
  });

  const total = rows.length;
  const totalPages = Math.max(1, Math.ceil(total / state.pageSize));
  if (state.page > totalPages) state.page = totalPages;

  const start = (state.page - 1) * state.pageSize;
  const slice = rows.slice(start, start + state.pageSize);

  summaryEl.textContent = `${total.toLocaleString("en-AU")} matching suburbs`;

  if (!slice.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="empty-cell">No suburbs match your current filters.</td></tr>`;
    pageInfoEl.textContent = "0 results";
    prevBtn.disabled = true;
    nextBtn.disabled = true;
    return;
  }

  const comparedSet = new Set(state.comparedKeys);
  const html = slice
    .map((r) => {
      const key = makeKey(r.st, r.s);
      const isCmp = comparedSet.has(key);
      const subMeta = [r.pc, r.lga].filter(Boolean).join(" · ");
      const yoyClass = r.yoy == null ? "delta-na" : r.yoy >= 0 ? "delta-pos" : "delta-neg";
      const cagrClass = r.cagr == null ? "delta-na" : r.cagr >= 0 ? "delta-pos" : "delta-neg";

      return `
        <tr class="${isCmp ? "is-compared" : ""}" data-key="${escapeHtml(key)}">
          <td>
            <div class="suburb-cell">
              <span class="suburb-name">${escapeHtml(r.s)}</span>
              ${subMeta ? `<span class="suburb-submeta">${escapeHtml(subMeta)}</span>` : ""}
            </div>
          </td>
          <td><span class="state-badge state-${r.st}">${r.st}</span></td>
          <td class="num mono" style="font-weight:600">${fmtAUDExact(r.lm)}</td>
          <td class="num mono ${yoyClass}">${fmtPct(r.yoy)}</td>
          <td class="num mono ${cagrClass}">${fmtPct(r.cagr)}</td>
          <td class="num mono" style="color:var(--ink-secondary)">${fmtInt(r.ls)}</td>
          <td class="num mono" style="font-size:12px;color:var(--ink-muted)">${escapeHtml(r.lp)}</td>
          <td>${buildSparklineSVG(r.pts)}</td>
          <td class="action-col">
            <button
              class="compare-toggle-btn ${isCmp ? "active" : ""}"
              type="button"
              data-key="${escapeHtml(key)}"
            >${isCmp ? "Comparing" : "+ Compare"}</button>
          </td>
        </tr>
      `;
    })
    .join("");

  tbody.innerHTML = html;

  tbody.querySelectorAll(".compare-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      toggleCompare(btn.dataset.key);
    });
  });

  tbody.querySelectorAll("tr[data-key]").forEach((tr) => {
    tr.style.cursor = "pointer";
    tr.addEventListener("click", () => toggleCompare(tr.dataset.key));
  });

  pageInfoEl.textContent = `Showing ${(start + 1).toLocaleString("en-AU")}–${Math.min(
    start + state.pageSize,
    total
  ).toLocaleString("en-AU")} of ${total.toLocaleString("en-AU")} · Page ${state.page} of ${totalPages}`;
  prevBtn.disabled = state.page <= 1;
  nextBtn.disabled = state.page >= totalPages;
}

function toggleCompare(key) {
  if (state.comparedKeys.includes(key)) {
    state.comparedKeys = state.comparedKeys.filter((k) => k !== key);
  } else {
    if (state.comparedKeys.length >= 5) {
      state.comparedKeys.shift();
    }
    state.comparedKeys.push(key);
  }
  renderAll();
}

function renderSearchDropdown() {
  const dd = document.getElementById("search-dropdown");
  const q = state.searchQuery.trim().toLowerCase();
  if (!q) {
    dd.classList.add("hidden");
    return;
  }

  const universe = getActiveUniverse();
  const matches = universe
    .filter(
      (r) =>
        r.s.toLowerCase().includes(q) ||
        (r.pc && r.pc.includes(q)) ||
        (r.lga && r.lga.toLowerCase().includes(q))
    )
    .sort((a, b) => {
      const aStarts = a.s.toLowerCase().startsWith(q) ? 0 : 1;
      const bStarts = b.s.toLowerCase().startsWith(q) ? 0 : 1;
      return aStarts - bStarts || (b.ls || 0) - (a.ls || 0);
    })
    .slice(0, 8);

  if (!matches.length) {
    dd.classList.add("hidden");
    return;
  }

  dd.innerHTML = matches
    .map((r) => {
      const key = makeKey(r.st, r.s);
      const sub = [r.pc, r.lga].filter(Boolean).join(" · ");
      return `
        <button class="search-option" type="button" data-key="${escapeHtml(key)}">
          <span class="search-opt-main">
            <span class="state-badge state-${r.st}">${r.st}</span>
            <span class="search-opt-name">${escapeHtml(r.s)}</span>
            ${sub ? `<span class="search-opt-meta">${escapeHtml(sub)}</span>` : ""}
          </span>
          <span class="search-opt-price">${fmtAUD(r.lm)}</span>
        </button>
      `;
    })
    .join("");

  dd.classList.remove("hidden");

  dd.querySelectorAll(".search-option").forEach((opt) => {
    opt.addEventListener("click", () => {
      const k = opt.dataset.key;
      if (!state.comparedKeys.includes(k)) {
        if (state.comparedKeys.length >= 5) state.comparedKeys.shift();
        state.comparedKeys.push(k);
      }
      dd.classList.add("hidden");
      renderAll();
    });
  });
}

function renderAll() {
  const universe = getActiveUniverse();
  const { validMap, activeKeys } = getActiveComparedItems(universe);
  renderCoverageNotice();
  renderKPIs(universe);
  renderCompareChips(validMap, activeKeys);
  renderChart(universe, validMap, activeKeys);
  renderTable(getFilteredRows());
}

function exportFilteredCSV() {
  const rows = getFilteredRows();
  const header = [
    "state",
    "suburb",
    "postcode",
    "lga",
    "property_type",
    "granularity",
    "latest_period",
    "latest_median_aud",
    "yoy_pct",
    "cagr_5y_pct",
    "latest_sales_count",
  ];
  const lines = [header.join(",")];
  for (const r of rows) {
    lines.push(
      [
        r.st,
        `"${(r.s || "").replace(/"/g, '""')}"`,
        r.pc || "",
        `"${(r.lga || "").replace(/"/g, '""')}"`,
        r.t,
        r.g,
        r.lp,
        r.lm,
        r.yoy ?? "",
        r.cagr ?? "",
        r.ls ?? "",
      ].join(",")
    );
  }
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `au-suburb-prices-${state.filterState.toLowerCase()}-${state.filterType}-${state.filterGran}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

function renderSourcesModal() {
  const body = document.getElementById("sources-body");
  const meta = state.raw?.meta;
  if (!meta) return;

  const blocks = ["NSW", "VIC", "SA"].map((st) => {
    const src = meta.sources[st];
    const count = meta.unique_suburbs[st] || 0;
    return `
      <div class="source-block">
        <h3><span class="state-badge state-${st}">${st}</span> ${escapeHtml(src.name)}</h3>
        <p><strong>Coverage:</strong> ${escapeHtml(src.coverage)} (${count.toLocaleString("en-AU")} suburbs tracked)</p>
        <p><strong>Accessed via:</strong> ${escapeHtml(src.access_via)}</p>
        <p><strong>Licence:</strong> ${escapeHtml(src.license)}</p>
        <p>
          <a href="${escapeHtml(src.official_url)}" target="_blank" rel="noopener">Official Portal</a>
          ${
            src.mirror_url && src.mirror_url !== src.official_url
              ? ` &middot; <a href="${escapeHtml(src.mirror_url)}" target="_blank" rel="noopener">Open Mirror / Pipeline</a>`
              : ""
          }
        </p>
      </div>
    `;
  });

  body.innerHTML = blocks.join("");
}

function bindEvents() {
  // State tabs
  document.querySelectorAll("#state-tabs .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#state-tabs .seg-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      state.filterState = btn.dataset.state;
      state.page = 1;
      renderAll();
    });
  });

  // Type tabs
  document.querySelectorAll("#type-tabs .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#type-tabs .seg-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      state.filterType = btn.dataset.type;
      state.page = 1;
      renderAll();
    });
  });

  // Granularity tabs
  document.querySelectorAll("#granularity-tabs .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#granularity-tabs .seg-btn").forEach((b) => {
        b.classList.remove("active");
        b.setAttribute("aria-selected", "false");
      });
      btn.classList.add("active");
      btn.setAttribute("aria-selected", "true");
      state.filterGran = btn.dataset.gran;
      state.page = 1;
      renderAll();
    });
  });

  // Chart mode tabs
  document.querySelectorAll("#chart-mode-tabs .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#chart-mode-tabs .seg-btn").forEach((b) =>
        b.classList.remove("active")
      );
      btn.classList.add("active");
      state.chartMode = btn.dataset.mode;
      renderAll();
    });
  });

  // Benchmark checkbox
  document.getElementById("toggle-benchmark").addEventListener("change", (e) => {
    state.showBenchmark = e.target.checked;
    renderAll();
  });

  // Reset compare
  document.getElementById("btn-reset-compare").addEventListener("click", () => {
    state.comparedKeys = [];
    renderAll();
  });

  // Search input
  const searchEl = document.getElementById("suburb-search");
  searchEl.addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    state.page = 1;
    renderSearchDropdown();
    renderTable(getFilteredRows());
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(".search-wrapper")) {
      document.getElementById("search-dropdown").classList.add("hidden");
    }
  });

  // Quick presets
  document.querySelectorAll("#quick-presets .preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#quick-presets .preset-btn").forEach((b) =>
        b.classList.remove("active")
      );
      btn.classList.add("active");
      state.preset = btn.dataset.preset;
      state.page = 1;

      if (state.preset === "top_yoy") {
        state.sortKey = "yoy";
        state.sortDir = "desc";
      } else if (state.preset === "top_cagr") {
        state.sortKey = "cagr";
        state.sortDir = "desc";
      } else if (state.preset === "expensive") {
        state.sortKey = "lm";
        state.sortDir = "desc";
      } else if (state.preset === "affordable") {
        state.sortKey = "lm";
        state.sortDir = "asc";
      } else if (state.preset === "volume") {
        state.sortKey = "ls";
        state.sortDir = "desc";
      } else {
        state.sortKey = "lm";
        state.sortDir = "desc";
      }
      renderTable(getFilteredRows());
    });
  });

  // Table header sorting
  document.querySelectorAll("#suburb-table thead th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const key = th.dataset.sort;
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = key === "s" ? "asc" : "desc";
      }
      state.page = 1;
      renderTable(getFilteredRows());
    });
  });

  // Pagination
  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (state.page > 1) {
      state.page -= 1;
      renderTable(getFilteredRows());
    }
  });
  document.getElementById("btn-next-page").addEventListener("click", () => {
    state.page += 1;
    renderTable(getFilteredRows());
  });

  // Export CSV
  document.getElementById("btn-export-csv").addEventListener("click", exportFilteredCSV);

  // Modal
  const dialog = document.getElementById("sources-dialog");
  document.getElementById("btn-sources-modal").addEventListener("click", () => {
    renderSourcesModal();
    dialog.showModal();
  });
  document.getElementById("btn-close-modal").addEventListener("click", () => dialog.close());
  dialog.addEventListener("click", (e) => {
    if (e.target === dialog) dialog.close();
  });
}

async function fetchDashboardData() {
  const candidates = [
    "./data/processed/dashboard_data.json",
    "../data/processed/dashboard_data.json",
  ];
  let lastError = null;
  for (const url of candidates) {
    try {
      const res = await fetch(url);
      if (res.ok) return await res.json();
      lastError = new Error(`HTTP ${res.status} (${url})`);
    } catch (err) {
      lastError = err;
    }
  }
  throw lastError || new Error("Unable to load dashboard_data.json");
}

async function init() {
  bindEvents();
  try {
    const payload = window.__EMBEDDED_DASHBOARD_DATA__ || (await fetchDashboardData());

    state.raw = payload;
    const totalSuburbs = Object.values(payload.meta.unique_suburbs || {}).reduce(
      (a, b) => a + b,
      0
    );
    const updated = (payload.meta.generated_at || "").slice(0, 10);
    document.getElementById(
      "dataset-freshness"
    ).textContent = `${totalSuburbs.toLocaleString("en-AU")} suburbs · Updated ${updated}`;

    renderAll();
  } catch (err) {
    document.getElementById("suburb-tbody").innerHTML = `
      <tr>
        <td colspan="9" class="empty-cell">
          Failed to load dataset (${escapeHtml(err.message)}). Run <code>python -m pipeline.run</code> and serve the repository root over HTTP.
        </td>
      </tr>
    `;
  }
}

document.addEventListener("DOMContentLoaded", init);
