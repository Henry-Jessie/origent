(function () {
  "use strict";

  const M = window.ORIGENT_METRICS;
  if (!M) {
    console.error("ORIGENT_METRICS not loaded.");
    return;
  }

  // metrics.json keeps the trainers' 0-indexed ids: Miles rollout r performs GRPO update r + 1 and saves
  // checkpoint iter_r (r + 1 updates done), and SFT steps start at 0 too. Charts count completed updates,
  // so shift every id by one; eval series store OriGent-SFT as iter 0 (no updates), which stays at 0.
  ["rl_curve", "rl_trainlog", "rl_traj", "rl_infra", "sft_curve"].forEach((k) => M[k].forEach((d) => { d.step += 1; }));
  M.rl_epoch_series.forEach((d) => { d.rollout += 1; });
  ["hwe_eval_curve", "rl_eval_tokens"].forEach((k) => M[k].forEach((d) => { if (d.iter > 0) d.iter += 1; }));

  const NS = "http://www.w3.org/2000/svg";
  const tooltip = document.getElementById("chart-tooltip");

  // Keep in sync with :root in styles.css
  const C = {
    base: "#c0c6cc",
    sft: "#57a27b",
    rl: "#164f36",
    other: "#6b7580",
    gold: "#b8860b",
    ink: "#1e2226",
    ink2: "#4a5157",
    ink3: "#737b83",
    grid: "#e6e9eb",
    axis: "#9aa1a8",
  };

  function el(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      node.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function showTip(evt, html) {
    tooltip.innerHTML = html;
    tooltip.classList.add("visible");
    const pad = 14;
    const rect = tooltip.getBoundingClientRect();
    let x = evt.clientX + pad;
    let y = evt.clientY - rect.height - 10;
    if (x + rect.width > window.innerWidth - 10) {
      x = evt.clientX - rect.width - pad;
    }
    if (y < 10) {
      y = evt.clientY + pad;
    }
    tooltip.style.left = `${Math.max(8, x)}px`;
    tooltip.style.top = `${Math.max(8, y)}px`;
  }

  function hideTip() {
    tooltip.classList.remove("visible");
  }

  // The tooltip is position:fixed, so scrolling would leave it floating over the wrong chart
  window.addEventListener("scroll", hideTip, { passive: true });

  function fmt(n, digits = 1) {
    return Number(n).toFixed(digits);
  }

  /* =========================================================
     1. HWE-Bench v1.1 Main Leaderboard (Horizontal Bar Chart)
     ========================================================= */
  function renderLeaderboard() {
    const wrap = document.getElementById("chart-leaderboard");
    const rows = M.leaderboard_v11;

    const rowH = 32;
    const padL = 168;
    const padR = 92;
    const padT = 6;
    const padB = 28;
    const W = 580;
    const H = padT + rows.length * rowH + padB;
    const plotW = W - padL - padR;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "HWE-Bench v1.1 Leaderboard" }, wrap);

    [0, 20, 40, 60, 80, 100].forEach((tick) => {
      const x = padL + (tick / 100) * plotW;
      el("line", { x1: x, y1: padT, x2: x, y2: H - padB, stroke: tick === 0 ? C.axis : C.grid }, svg);
      const t = el("text", { x, y: H - 8, "text-anchor": "middle", fill: C.ink3, "font-size": 11 }, svg);
      t.textContent = `${tick}%`;
    });

    rows.forEach((r, idx) => {
      const y = padT + idx * rowH;
      const barH = 18;
      const barY = y + (rowH - barH) / 2;
      const barW = (r.pct / 100) * plotW;
      const isRL = r.model.startsWith("OriGent-RL");
      const isSFT = r.model.startsWith("OriGent-SFT");
      const isBase = r.model.includes("(Base)");
      const ours = isRL || isSFT;

      let fill = C.other;
      if (isRL) fill = C.rl;
      else if (isSFT) fill = C.sft;
      else if (isBase) fill = C.base;

      // Bar: square at the baseline, rounded at the data end
      const bw = Math.max(4, barW);
      el("path", { d: `M${padL},${barY} h${bw - 3} a3,3 0 0 1 3,3 v${barH - 6} a3,3 0 0 1 -3,3 h${-(bw - 3)} Z`, fill }, svg);

      const lbl = el("text", {
        x: padL - 12,
        y: barY + barH / 2 + 4,
        "text-anchor": "end",
        fill: C.ink,
        "font-size": 12.5,
        "font-weight": ours ? "600" : "400",
      }, svg);
      lbl.textContent = r.model;

      const val = el("text", {
        x: padL + barW + 8,
        y: barY + barH / 2 + 4,
        fill: ours ? C.ink : C.ink2,
        "font-size": 12,
        "font-weight": ours ? "600" : "400",
      }, svg);
      val.textContent = `${fmt(r.pct, 1)}% (${Number.isInteger(r.solved) ? r.solved : fmt(r.solved, 1)})`;

      // Interactive overlay
      const hit = el("rect", { x: 0, y, width: W, height: rowH, fill: "transparent", style: "cursor:pointer" }, svg);
      hit.addEventListener("mousemove", (evt) => {
        showTip(
          evt,
          `<div class="tt-title">${r.model}</div>
           <div class="tt-row"><span class="tt-key">Solved</span><span>${fmt(r.solved, 1)} / 417 (${fmt(r.pct, 1)}%)</span></div>
           <div class="tt-row"><span class="tt-key">Category</span><span>${r.category}</span></div>
           <div class="tt-row"><span class="tt-key">Harness</span><span>${r.harness}</span></div>` +
            (r.runs ? `<div class="tt-row"><span class="tt-key">3 Runs</span><span>${r.runs}</span></div>` : "")
        );
      });
      hit.addEventListener("mouseleave", hideTip);
    });
  }

  /* =========================================================
     2. Per-Repository Breakdown (6 Unseen HWE-Bench v1.1 Repos)
     ========================================================= */
  function renderPerRepoChart() {
    const wrap = document.getElementById("chart-per-repo");
    wrap.innerHTML = "";
    const repos = M.per_repo;
    const W = 480;
    const H = 320;
    const padL = 44;
    const padR = 16;
    const padT = 22;
    const padB = 64;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Per-repository solve rate breakdown" }, wrap);

    [0, 20, 40, 60, 80, 100].forEach((tick) => {
      const y = padT + plotH - (tick / 100) * plotH;
      el("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: tick === 0 ? C.axis : C.grid }, svg);
      const t = el("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: C.ink3, "font-size": 10.5 }, svg);
      t.textContent = `${tick}%`;
    });

    const groupW = plotW / repos.length;
    const barW = Math.min(18, (groupW - 22) / 3);
    const gap = 2;

    repos.forEach((r, idx) => {
      const cx = padL + idx * groupW + groupW / 2;
      const startX = cx - (barW * 3 + gap * 2) / 2;
      const series = [
        { key: "Base", pct: r.base_pct, color: C.base },
        { key: "SFT", pct: r.sft_pct, color: C.sft },
        { key: "RL", pct: r.rl_pct, color: C.rl },
      ];

      series.forEach((s, j) => {
        const bx = startX + j * (barW + gap);
        const bh = (s.pct / 100) * plotH;
        const by = padT + plotH - bh;
        el("path", { d: `M${bx},${by + bh} v${-(bh - 3)} a3,3 0 0 1 3,-3 h${barW - 6} a3,3 0 0 1 3,3 v${bh - 3} Z`, fill: s.color }, svg);
      });

      // RL value, centered on the RL bar; lifted above SFT when SFT is taller
      const topY = padT + plotH - (Math.max(r.rl_pct, r.sft_pct) / 100) * plotH - 6;
      const topLbl = el("text", {
        x: startX + 2 * (barW + gap) + barW / 2,
        y: topY,
        "text-anchor": "middle",
        fill: C.ink,
        "font-size": 10.5,
        "font-weight": "600",
      }, svg);
      topLbl.textContent = `${fmt(r.rl_pct, 1)}%`;

      const lbl = el("text", { x: cx, y: H - 34, "text-anchor": "middle", fill: C.ink, "font-size": 11, "font-weight": "500" }, svg);
      lbl.textContent = r.short;
      const sub = el("text", { x: cx, y: H - 19, "text-anchor": "middle", fill: C.ink3, "font-size": 10 }, svg);
      sub.textContent = `n = ${r.total}`;

      const hit = el("rect", { x: padL + idx * groupW, y: padT, width: groupW, height: plotH + padB, fill: "transparent", style: "cursor:pointer" }, svg);
      hit.addEventListener("mousemove", (evt) => {
        const gainBase = r.rl_pct - r.base_pct;
        const gainSft = r.rl_pct - r.sft_pct;
        showTip(
          evt,
          `<div class="tt-title">${r.repo} (${r.total} tasks)</div>
           <div class="tt-row"><span class="tt-key">Base</span><span>${r.base} / ${r.total} (${fmt(r.base_pct, 1)}%)</span></div>
           <div class="tt-row"><span class="tt-key">OriGent-SFT</span><span>${fmt(r.sft_mean, 1)} / ${r.total} (${fmt(r.sft_pct, 1)}%)</span></div>
           <div class="tt-row"><span class="tt-key">OriGent-RL</span><span>${fmt(r.rl_mean, 1)} / ${r.total} (${fmt(r.rl_pct, 1)}%)</span></div>
           <div class="tt-row"><span class="tt-key">Gain vs Base</span><span>+${fmt(gainBase, 1)} pp</span></div>
           <div class="tt-row"><span class="tt-key">RL vs SFT</span><span>${gainSft >= 0 ? "+" : ""}${fmt(gainSft, 1)} pp</span></div>`
        );
      });
      hit.addEventListener("mouseleave", hideTip);
    });

    // Populate table
    const tbody = document.getElementById("per-repo-tbody");
    tbody.innerHTML = "";
    repos.forEach((r) => {
      const tr = document.createElement("tr");
      const dBase = r.rl_pct - r.base_pct;
      const dSft = r.rl_pct - r.sft_pct;
      tr.innerHTML = `
        <td>${r.repo}</td>
        <td class="num">${r.total}</td>
        <td class="num">${r.base} (${fmt(r.base_pct, 1)}%)</td>
        <td class="num">${fmt(r.sft_mean, 1)} (${fmt(r.sft_pct, 1)}%)</td>
        <td class="num strong">${fmt(r.rl_mean, 1)} (${fmt(r.rl_pct, 1)}%)</td>
        <td class="num">+${fmt(dBase, 1)}</td>
        <td class="num">${dSft >= 0 ? "+" : ""}${fmt(dSft, 1)}</td>
      `;
      tbody.appendChild(tr);
    });
    const trAll = document.createElement("tr");
    trAll.className = "row-total";
    trAll.innerHTML = `
      <td>All 417 tasks</td>
      <td class="num">417</td>
      <td class="num">170.0 (40.8%)</td>
      <td class="num">278.7 (66.8%)</td>
      <td class="num">309.3 (74.2%)</td>
      <td class="num">+33.4</td>
      <td class="num">+7.4</td>
    `;
    tbody.appendChild(trAll);
  }

  /* =========================================================
     3. HWE-Bench v1.1 Evaluation Curve Across GRPO Updates
     ========================================================= */
  function renderHweRlProgressChart() {
    const wrap = document.getElementById("chart-hwe-rl-curve");
    wrap.innerHTML = "";
    const pts = M.hwe_eval_curve;
    const W = 1064;
    const H = 340;
    const padL = 56;
    const padR = 32;
    const padT = 12;
    const padB = 46;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const yMin = 63;
    const yMax = 77;

    const xOf = (iter) => padL + (iter / 51) * plotW;
    const yOf = (pct) => padT + plotH - ((pct - yMin) / (yMax - yMin)) * plotH;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "HWE-Bench v1.1 evaluation progression across GRPO updates" }, wrap);

    [64, 66, 68, 70, 72, 74, 76].forEach((tick) => {
      const y = yOf(tick);
      el("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: C.grid }, svg);
      const t = el("text", { x: padL - 10, y: y + 4, "text-anchor": "end", fill: C.ink3, "font-size": 11 }, svg);
      t.textContent = `${tick}%`;
    });

    [0, 4, 10, 16, 22, 28, 34, 40, 46, 51].forEach((iter) => {
      const x = xOf(iter);
      const t = el("text", { x, y: H - 18, "text-anchor": "middle", fill: C.ink3, "font-size": 11 }, svg);
      t.textContent = iter === 0 ? "0 (SFT)" : `${iter}`;
    });
    el("line", { x1: padL, y1: padT + plotH, x2: W - padR, y2: padT + plotH, stroke: C.axis }, svg);
    const xl = el("text", { x: padL + plotW / 2, y: H - 2, "text-anchor": "middle", fill: C.ink2, "font-size": 11.5 }, svg);
    xl.textContent = "GRPO updates completed (64 groups × 8 rollouts per update)";

    // Reference line: OriGent-SFT (66.8%)
    const ySft = yOf(66.83);
    el("line", { x1: padL, y1: ySft, x2: W - padR, y2: ySft, stroke: C.sft, "stroke-width": 1.5, "stroke-dasharray": "6,4" }, svg);
    const sftLbl = el("text", { x: W - padR - 4, y: ySft + 16, "text-anchor": "end", fill: C.ink2, "font-size": 11 }, svg);
    sftLbl.textContent = "OriGent-SFT start: 66.8% (278.7 / 417)";

    // Shaded min-max band
    const upper = pts.map((p) => `${xOf(p.iter)},${yOf(p.max_pct)}`).join(" ");
    const lower = pts.slice().reverse().map((p) => `${xOf(p.iter)},${yOf(p.min_pct)}`).join(" ");
    el("polygon", { points: `${upper} ${lower}`, fill: "rgba(22, 79, 54, 0.12)" }, svg);

    // Individual runs
    pts.forEach((p) => {
      const x = xOf(p.iter);
      p.runs.forEach((solved) => {
        const y = yOf((100 * solved) / 417);
        el("circle", { cx: x, cy: y, r: 2.5, fill: C.rl, opacity: 0.35 }, svg);
      });
    });

    // Mean trajectory
    const pathD = pts.map((p, i) => `${i === 0 ? "M" : "L"}${xOf(p.iter)},${yOf(p.pct)}`).join(" ");
    el("path", { d: pathD, fill: "none", stroke: C.rl, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);

    pts.forEach((p) => {
      el("circle", {
        cx: xOf(p.iter),
        cy: yOf(p.pct),
        r: p.iter === 51 ? 5 : 3.5,
        fill: p.iter === 0 ? C.sft : C.rl,
        stroke: "#ffffff",
        "stroke-width": 2,
      }, svg);
    });

    // Direct label at the final checkpoint
    const fx = xOf(51);
    const fy = yOf(74.17);
    const ftxt = el("text", { x: fx - 12, y: fy - 14, "text-anchor": "end", fill: C.ink, "font-size": 12, "font-weight": "600" }, svg);
    ftxt.textContent = "OriGent-RL: 74.2% (+7.4 pp over SFT)";

    // Hover crosshair & hit regions
    const cross = el("line", { x1: 0, y1: padT, x2: 0, y2: padT + plotH, stroke: C.axis, "stroke-dasharray": "3,3", opacity: 0 }, svg);
    const hoverDot = el("circle", { cx: 0, cy: 0, r: 5.5, fill: C.rl, stroke: "#ffffff", "stroke-width": 2, opacity: 0 }, svg);

    const overlay = el("rect", { x: padL, y: padT, width: plotW, height: plotH, fill: "transparent", style: "cursor:crosshair" }, svg);
    overlay.addEventListener("mousemove", (evt) => {
      const rect = svg.getBoundingClientRect();
      const svgX = ((evt.clientX - rect.left) / rect.width) * W;
      let best = pts[0];
      let bestDist = Infinity;
      pts.forEach((p) => {
        const d = Math.abs(xOf(p.iter) - svgX);
        if (d < bestDist) {
          bestDist = d;
          best = p;
        }
      });
      const cx = xOf(best.iter);
      const cy = yOf(best.pct);
      cross.setAttribute("x1", cx);
      cross.setAttribute("x2", cx);
      cross.setAttribute("opacity", "1");
      hoverDot.setAttribute("cx", cx);
      hoverDot.setAttribute("cy", cy);
      hoverDot.setAttribute("opacity", "1");

      const deltaSft = best.mean - 278.7;
      const deltaBase = best.pct - 40.8;
      showTip(
        evt,
        `<div class="tt-title">${best.iter === 0 ? "OriGent-SFT (step 0)" : `After ${best.iter} GRPO updates`}</div>
         <div class="tt-row"><span class="tt-key">3-Run Mean</span><span>${fmt(best.mean, 1)} / 417 (${fmt(best.pct, 1)}%)</span></div>
         <div class="tt-row"><span class="tt-key">Individual Runs</span><span>${best.runs.join(" / ")}</span></div>
         <div class="tt-row"><span class="tt-key">vs. SFT Init</span><span>${deltaSft >= 0 ? "+" : ""}${fmt(deltaSft, 1)} tasks</span></div>
         <div class="tt-row"><span class="tt-key">vs. Base Model</span><span>+${fmt(deltaBase, 1)} pp</span></div>`
      );
    });
    overlay.addEventListener("mouseleave", () => {
      cross.setAttribute("opacity", "0");
      hoverDot.setAttribute("opacity", "0");
      hideTip();
    });
  }

  /* =========================================================
     Reusable Generic Multi-Series Line Chart
     ========================================================= */
  function drawLineChart(containerId, opts) {
    const wrap = document.getElementById(containerId);
    wrap.innerHTML = "";
    const {
      data,
      xKey,
      series,
      yMin,
      yMax,
      yTicks,
      xTicks,
      yFmt = (v) => String(v),
      xLabel = "",
      logScale = false,
      areaSeriesIdx = -1,
      tooltipTitle = (d) => `Step ${d[xKey]}`,
      width = 510,
      height = 255,
      decorate = null,
      xMin: xMinOpt = null,
    } = opts;

    const W = width;
    const H = height;
    const padL = 56;
    const padR = 18;
    const padT = 18;
    const padB = 42;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;

    const xMin = xMinOpt ?? data[0][xKey];  // a chart may start before its first data point
    const xMax = data[data.length - 1][xKey];
    const xOf = (v) => padL + ((v - xMin) / Math.max(1e-9, xMax - xMin)) * plotW;
    const yMap = (v) => (logScale ? Math.log10(Math.max(v, 1e-6)) : v);
    const ymMin = yMap(yMin);
    const ymMax = yMap(yMax);
    const yOf = (v) => padT + plotH - ((yMap(v) - ymMin) / Math.max(1e-9, ymMax - ymMin)) * plotH;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` }, wrap);

    yTicks.forEach((tk) => {
      const y = yOf(tk);
      el("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: C.grid }, svg);
      const t = el("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: C.ink3, "font-size": 10.5 }, svg);
      t.textContent = yFmt(tk);
    });

    xTicks.forEach((tk) => {
      const x = xOf(tk);
      const t = el("text", { x, y: H - 18, "text-anchor": "middle", fill: C.ink3, "font-size": 10.5 }, svg);
      t.textContent = String(tk);
    });
    el("line", { x1: padL, y1: padT + plotH, x2: W - padR, y2: padT + plotH, stroke: C.axis }, svg);
    if (xLabel) {
      const xl = el("text", { x: padL + plotW / 2, y: H - 3, "text-anchor": "middle", fill: C.ink2, "font-size": 10.5 }, svg);
      xl.textContent = xLabel;
    }
    if (decorate) decorate(svg, { xOf, yOf, padT, plotH });

    series.forEach((s, si) => {
      const valid = data.filter((d) => d[s.key] !== null && d[s.key] !== undefined);
      if (!valid.length) return;
      if (s.se) {
        // Error band: value +- the per-point standard error stored under s.se
        const up = valid.map((d) => `${xOf(d[xKey])},${yOf(d[s.key] + d[s.se])}`);
        const down = valid.slice().reverse().map((d) => `${xOf(d[xKey])},${yOf(d[s.key] - d[s.se])}`);
        el("polygon", { points: up.concat(down).join(" "), fill: s.band }, svg);
      }
      const dPath = valid.map((d, i) => `${i === 0 ? "M" : "L"}${xOf(d[xKey])},${yOf(d[s.key])}`).join(" ");
      if (si === areaSeriesIdx) {
        const areaD = `${dPath} L${xOf(valid[valid.length - 1][xKey])},${padT + plotH} L${xOf(valid[0][xKey])},${padT + plotH} Z`;
        el("path", { d: areaD, fill: s.area || "rgba(22,79,54,0.08)" }, svg);
      }
      el("path", {
        d: dPath,
        fill: "none",
        stroke: s.color,
        "stroke-width": s.width || 2,
        "stroke-dasharray": s.dash || "none",
        "stroke-linejoin": "round",
      }, svg);
    });

    const cross = el("line", { x1: 0, y1: padT, x2: 0, y2: padT + plotH, stroke: C.axis, "stroke-dasharray": "3,3", opacity: 0 }, svg);
    const dots = series.map((s) =>
      el("circle", { cx: 0, cy: 0, r: 4, fill: s.color, stroke: "#ffffff", "stroke-width": 1.8, opacity: 0 }, svg)
    );

    const overlay = el("rect", { x: padL, y: padT, width: plotW, height: plotH, fill: "transparent", style: "cursor:crosshair" }, svg);
    overlay.addEventListener("mousemove", (evt) => {
      const rect = svg.getBoundingClientRect();
      const svgX = ((evt.clientX - rect.left) / rect.width) * W;
      let best = data[0];
      let bestD = Infinity;
      for (const d of data) {
        const dist = Math.abs(xOf(d[xKey]) - svgX);
        if (dist < bestD) {
          bestD = dist;
          best = d;
        }
      }
      const cx = xOf(best[xKey]);
      cross.setAttribute("x1", cx);
      cross.setAttribute("x2", cx);
      cross.setAttribute("opacity", "1");
      let rowsHtml = `<div class="tt-title">${tooltipTitle(best)}</div>`;
      series.forEach((s, i) => {
        const val = best[s.key];
        if (val !== null && val !== undefined) {
          dots[i].setAttribute("cx", cx);
          dots[i].setAttribute("cy", yOf(val));
          dots[i].setAttribute("opacity", "1");
          rowsHtml += `<div class="tt-row"><span class="tt-key"><i class="tt-swatch" style="background:${s.color}"></i>${s.label}</span><span>${s.fmt ? s.fmt(val, best) : val}</span></div>`;
        } else {
          dots[i].setAttribute("opacity", "0");
        }
      });
      showTip(evt, rowsHtml);
    });
    overlay.addEventListener("mouseleave", () => {
      cross.setAttribute("opacity", "0");
      dots.forEach((d) => d.setAttribute("opacity", "0"));
      hideTip();
    });
  }

  /* =========================================================
     4. RL Training Telemetry
     ========================================================= */
  let rlStabilityMode = "kl";
  let trajMode = "turns";
  let evalTokMode = "overall";
  let infraMode = "rate";

  function setLegend(id, series) {
    document.getElementById(id).innerHTML = series
      .map((s) => `<span class="legend-item"><span class="swatch-line${s.dash ? " dashed" : ""}" style="${s.dash ? "color" : "background"}:${s.color}"></span>${s.label}</span>`)
      .join("");
  }

  function gcFixDecorate(svg, { xOf, padT, plotH }) {
    const x = xOf(12.5);
    el("line", { x1: x, y1: padT, x2: x, y2: padT + plotH, stroke: C.axis, "stroke-dasharray": "4,4" }, svg);
    el("text", { x: x + 5, y: padT + 11, fill: C.ink2, "font-size": 9.5 }, svg).textContent = "GC fix";
  }

  function renderRlTelemetry() {
    // 4b. Policy Entropy
    drawLineChart("chart-rl-entropy", {
      data: M.rl_curve,
      xKey: "step",
      yMin: 0.70,
      yMax: 0.98,
      yTicks: [0.70, 0.77, 0.84, 0.91, 0.98],
      xTicks: [1, 10, 20, 30, 40, 51],
      yFmt: (v) => fmt(v, 2),
      xLabel: "GRPO update step",
      areaSeriesIdx: 0,
      tooltipTitle: (d) => `GRPO step ${d.step}`,
      series: [
        { key: "entropy", label: "Policy entropy", color: C.rl, area: "rgba(22,79,54,0.08)", fmt: (v) => fmt(v, 4) },
      ],
    });

    // 4c. Train-rollout mismatch and gradient norm. Spikes at steps 5, 8, 40 and 44 are NaN logits that
    // SGLang replaced with -1e30, which made a few trajectories sample uniformly.
    const SPIKES = [5, 8, 40, 44];
    const tlByStep = Object.fromEntries(M.rl_trainlog.map((d) => [d.step, d]));
    const stabData = M.rl_curve.map((d) => ({
      ...d,
      logprob_gap: tlByStep[d.step].logprob_gap,
      out_band_pct: tlByStep[d.step].out_band_pct,
      gt2_pct: tlByStep[d.step].gt2_pct,
      lt_half_pct: tlByStep[d.step].lt_half_pct,
    }));
    const stab = {
      kl: {
        yMin: 0.0005, yMax: 0.05, yTicks: [0.001, 0.003, 0.01, 0.03], logScale: true,
        yFmt: (v) => v.toString(), xLabel: "GRPO update step (log y-axis)",
        key: "train_rollout_kl", label: "Train–rollout KL", color: C.rl, area: "rgba(22,79,54,0.08)",
        fmt: (v) => fmt(v, 5),
      },
      gap: {
        yMin: 0.01, yMax: 0.1, yTicks: [0.01, 0.02, 0.05, 0.1], logScale: true,
        yFmt: (v) => v.toString(), xLabel: "GRPO update step (log y-axis)",
        key: "logprob_gap", label: "Mean |log-prob gap|", color: C.rl, area: "rgba(22,79,54,0.08)",
        fmt: (v) => fmt(v, 4),
      },
      outband: {
        yMin: 0, yMax: 2.0, yTicks: [0, 0.5, 1.0, 1.5, 2.0], logScale: false,
        yFmt: (v) => `${v}%`, xLabel: "GRPO update step",
        key: "out_band_pct", label: "Ratio outside [0.8, 1.25]", color: C.rl, area: "rgba(22,79,54,0.08)",
        fmt: (v, d) => `${fmt(v, 2)}% (>2×: ${fmt(d.gt2_pct, 3)}%, <0.5×: ${fmt(d.lt_half_pct, 3)}%)`,
      },
      grad: {
        yMin: 0.01, yMax: 2.0, yTicks: [0.01, 0.03, 0.1, 0.5, 2.0], logScale: true,
        yFmt: (v) => v.toString(), xLabel: "GRPO update step (log y-axis)",
        key: "grad_norm", label: "Gradient norm", color: C.gold, area: "rgba(184,134,11,0.10)",
        fmt: (v) => fmt(v, 4),
      },
    }[rlStabilityMode];
    drawLineChart("chart-rl-stability", {
      data: stabData,
      xKey: "step",
      yMin: stab.yMin,
      yMax: stab.yMax,
      yTicks: stab.yTicks,
      xTicks: [1, 10, 20, 30, 40, 51],
      yFmt: stab.yFmt,
      xLabel: stab.xLabel,
      logScale: stab.logScale,
      areaSeriesIdx: 0,
      tooltipTitle: (d) => `GRPO step ${d.step}` + (SPIKES.includes(d.step) ? `<div class="tt-sub">NaN logits in inference, uniformly sampled tokens entered training</div>` : ""),
      decorate: (svg, { xOf, yOf }) => {
        SPIKES.forEach((step) => {
          const d = stabData.find((x) => x.step === step);
          const x = xOf(step), y = yOf(d[stab.key]);
          el("circle", { cx: x, cy: y, r: 5, fill: "none", stroke: C.ink2, "stroke-width": 1.2 }, svg);
          el("text", { x, y: y - 9, "text-anchor": "middle", fill: C.ink2, "font-size": 9.5 }, svg).textContent = "NaN";
        });
      },
      series: [{ key: stab.key, label: stab.label, color: stab.color, area: stab.area, fmt: stab.fmt }],
    });

    // 4h. Wall-clock per step: rollout (sampling, sandboxes, grading), training, and the rest (weight sync, saving)
    drawLineChart("chart-rl-time", {
      data: M.rl_trainlog,
      xKey: "step",
      yMin: 0,
      yMax: 15,
      yTicks: [0, 5, 10, 15],
      xTicks: [1, 10, 20, 30, 40, 51],
      yFmt: (v) => `${v} h`,
      xLabel: "GRPO update step",
      decorate: gcFixDecorate,
      tooltipTitle: (d) => `GRPO step ${d.step}<div class="tt-sub">${fmt(d.step_h, 2)} h in total</div>`,
      series: [
        { key: "other_h", label: "Weight sync and saving", color: C.other, dash: "5,3", fmt: (v) => `${fmt(v * 60, 0)} min` },
        { key: "train_h", label: "Training", color: C.gold, fmt: (v) => `${fmt(v * 60, 0)} min` },
        { key: "rollout_h", label: "Rollout", color: C.rl, fmt: (v) => `${fmt(v, 2)} h` },
      ],
    });

    // 4e. Dynamic filtering and infrastructure drops
    if (infraMode === "rate") {
      const sRate = [{ key: "fail_pct", label: "Infra drop rate", color: C.gold, area: "rgba(184,134,11,0.10)", fmt: (v) => `${fmt(v, 1)}%` }];
      setLegend("infra-legend", sRate);
      drawLineChart("chart-rl-infra", {
        data: M.rl_infra,
        xKey: "step",
        yMin: 0,
        yMax: 30,
        yTicks: [0, 10, 20, 30],
        xTicks: [1, 10, 20, 30, 40, 51],
        yFmt: (v) => `${v}%`,
        xLabel: "GRPO rollout step",
        areaSeriesIdx: 0,
        tooltipTitle: (d) =>
          `Rollout step ${d.step}<div class="tt-sub">${d.finished} finished groups: ${d.aborted} sandbox aborts, ${d.missing} missing rewards, ${d.uniform} corrupted sampling</div>`,
        series: sRate,
      });
    } else {
      const infraGroupData = M.rl_infra.map((d) => ({ ...d, infra_dropped: d.aborted + d.missing + d.uniform }));
      const sGroups = [
        { key: "drop_all1", label: "All-pass (8/8)", color: C.sft, fmt: (v) => `${v} groups` },
        { key: "infra_dropped", label: "Infra dropped", color: C.gold, fmt: (v) => `${v} groups` },
        { key: "drop_all0", label: "All-fail (0/8)", color: C.other, dash: "5,3", fmt: (v) => `${v} groups` },
      ];
      setLegend("infra-legend", sGroups);
      drawLineChart("chart-rl-infra", {
        data: infraGroupData,
        xKey: "step",
        yMin: 0,
        yMax: 40,
        yTicks: [0, 10, 20, 30, 40],
        xTicks: [1, 10, 20, 30, 40, 51],
        yFmt: (v) => String(v),
        xLabel: "GRPO rollout step",
        tooltipTitle: (d) => `Rollout step ${d.step}<div class="tt-sub">64 mixed groups kept for update</div>`,
        series: sGroups,
      });
    }

    // 4f. Agent behaviour per trajectory in the training batch
    const trajModes = {
      turns: { yMax: 400, yTicks: [0, 100, 200, 300, 400], unit: "", series: [
        { key: "turns_mean", label: "Mean turns", color: C.rl, fmt: (v) => fmt(v, 0) },
        { key: "turns_median", label: "Median turns", color: C.other, dash: "5,3", fmt: (v) => fmt(v, 0) },
      ] },
      tools: { yMax: 400, yTicks: [0, 100, 200, 300, 400], unit: "", series: [
        { key: "tools_mean", label: "Mean tool calls", color: C.rl, fmt: (v) => fmt(v, 0) },
        { key: "tools_median", label: "Median tool calls", color: C.other, dash: "5,3", fmt: (v) => fmt(v, 0) },
      ] },
      tokens: { yMax: 250, yTicks: [0, 50, 100, 150, 200, 250], unit: "K", series: [
        { key: "ep_resp_mean_k", label: "Mean output", color: C.rl, fmt: (v) => `${fmt(v, 1)}K` },
        { key: "ep_resp_median_k", label: "Median output", color: C.other, dash: "5,3", fmt: (v) => `${fmt(v, 1)}K` },
      ] },
      compactions: { yMax: 4, yTicks: [0, 1, 2, 3, 4], unit: "", series: [
        { key: "compactions", label: "Compactions per trajectory", color: C.rl, fmt: (v, d) => `${fmt(v, 2)} (${fmt(d.compacted_pct, 1)}% compacted at least once)` },
      ] },
      unfinished: { yMax: 25, yTicks: [0, 5, 10, 15, 20, 25], unit: "%", series: [
        { key: "timeout_pct", label: "Stopped by the 3-hour limit", color: C.gold, fmt: (v) => `${fmt(v, 1)}%` },
        { key: "truncated_pct", label: "Context truncated", color: C.other, dash: "5,3", fmt: (v) => `${fmt(v, 2)}%` },
      ] },
    };
    const tm = trajModes[trajMode];
    setLegend("traj-legend", tm.series);
    drawLineChart("chart-rl-traj", {
      data: M.rl_traj,
      xKey: "step",
      yMin: 0,
      yMax: tm.yMax,
      yTicks: tm.yTicks,
      xTicks: [1, 10, 20, 30, 40, 51],
      yFmt: (v) => `${v}${tm.unit}`,
      xLabel: "GRPO rollout step",
      tooltipTitle: (d) => `Rollout step ${d.step} (${d.n} trajectories, ${d.tito_samples.toLocaleString()} segments)`,
      series: tm.series,
    });

    // 4g. Generated tokens per task when evaluating each checkpoint on HWE-Bench v1.1
    const evalTokCfg = evalTokMode === "overall"
      ? {
          yMax: 200,
          yTicks: [0, 50, 100, 150, 200],
          series: [
            { key: "out_mean_k", label: "Mean", color: C.rl, fmt: (v) => `${fmt(v, 1)}K` },
            { key: "out_median_k", label: "Median", color: C.other, dash: "5,3", fmt: (v) => `${fmt(v, 1)}K` },
          ],
        }
      : {
          yMax: 320,
          yTicks: [0, 80, 160, 240, 320],
          series: [
            { key: "solved_k", label: "Solved tasks", color: C.rl, fmt: (v) => `${fmt(v, 1)}K` },
            { key: "unsolved_k", label: "Unsolved tasks", color: C.gold, dash: "5,3", fmt: (v) => `${fmt(v, 1)}K` },
          ],
        };
    setLegend("eval-tok-legend", evalTokCfg.series);
    drawLineChart("chart-eval-tokens", {
      data: M.rl_eval_tokens,
      xKey: "iter",
      yMin: 0,
      yMax: evalTokCfg.yMax,
      yTicks: evalTokCfg.yTicks,
      xTicks: [0, 10, 20, 30, 40, 51],
      yFmt: (v) => `${v}K`,
      xLabel: "GRPO updates completed by the evaluated checkpoint",
      tooltipTitle: (d) =>
        `${d.iter === 0 ? "OriGent-SFT (step 0)" : `After ${d.iter} updates`}<div class="tt-sub">${fmt(d.calls, 0)} model calls per task; solved ${fmt(d.solved_k, 0)}K, unsolved ${fmt(d.unsolved_k, 0)}K</div>`,
      series: evalTokCfg.series,
    });
  }

  /* =========================================================
     5. SFT Training Curves (Steps 1..906)
     ========================================================= */
  function renderSftCharts() {
    drawLineChart("chart-sft-loss", {
      data: M.sft_curve,
      xKey: "step",
      yMin: 0.65,
      yMax: 1.40,
      yTicks: [0.7, 0.85, 1.0, 1.15, 1.3],
      xTicks: [1, 180, 360, 540, 720, 906],
      yFmt: (v) => fmt(v, 2),
      xLabel: "SFT step",
      areaSeriesIdx: 0,
      tooltipTitle: (d) => `SFT step ${d.step}`,
      series: [
        { key: "loss", label: "Cross-entropy loss", color: C.sft, area: "rgba(87,162,123,0.12)", fmt: (v) => fmt(v, 4) },
      ],
    });

    drawLineChart("chart-sft-grad", {
      data: M.sft_curve,
      xKey: "step",
      yMin: 0.3,
      yMax: 6,
      yTicks: [0.3, 0.5, 1, 2, 5],
      xTicks: [1, 180, 360, 540, 720, 906],
      yFmt: (v) => v.toString(),
      xLabel: "SFT step (log y-axis)",
      logScale: true,
      areaSeriesIdx: 0,
      tooltipTitle: (d) => `SFT step ${d.step}`,
      series: [
        { key: "grad_norm", label: "Gradient norm", color: C.gold, area: "rgba(184,134,11,0.10)", fmt: (v) => fmt(v, 4) },
      ],
    });
  }

  /* =========================================================
     6. Same-Task Pass Rate Across RL Epochs
     ========================================================= */
  function renderEpochSeries() {
    // Gain = pass@1 of the tasks a rollout sampled minus the same tasks in an earlier epoch. Each point pools the
    // tasks of the rollouts within +-2 of it in the same epoch; the band is +-1 standard error of that pooled gain.
    const pts = M.rl_epoch_series;
    const pp = (v) => `${v > 0 ? "+" : ""}${fmt(v, 1)} pp`;
    const split = (pts.find((d) => d.epoch === 2).rollout + pts.filter((d) => d.epoch === 1).pop().rollout) / 2;
    const gainFmt = (se) => (v, d) => `${pp(v)} ± ${fmt(d[se], 1)} (${d.pool_n} tasks pooled)`;

    drawLineChart("chart-epoch-series", {
      data: pts,
      xKey: "rollout",
      // A narrow stub before step 18 stands for epoch 0 (steps 1-17), the reference for both gains.
      xMin: 13.5,
      width: 1064,
      height: 300,
      yMin: -4,
      yMax: 10,
      yTicks: [-4, 0, 4, 8],
      xTicks: [18, 25, 30, 35, 40, 45, 51],
      yFmt: (v) => (v === 0 ? "0" : `${v > 0 ? "+" : ""}${v} pp`),
      xLabel: "GRPO rollout step",
      tooltipTitle: (d) =>
        `Rollout ${d.rollout}, epoch ${d.epoch}<div class="tt-sub">${d.n} repeated tasks: ${fmt(d.cur, 1)}% now` +
        (d.e1 === null ? "" : `, ${fmt(d.e1, 1)}% in epoch 1`) + `, ${fmt(d.e0, 1)}% in epoch 0</div>`,
      decorate: (svg, { xOf, yOf, padT, plotH }) => {
        const xs = xOf(13.5);
        const x0 = xOf(pts[0].rollout - 0.5);
        el("rect", { x: xs, y: padT, width: x0 - xs, height: plotH, fill: "#eaf0f6" }, svg);
        el("text", { x: (xs + x0) / 2, y: padT + 14, "text-anchor": "middle", fill: C.ink2, "font-size": 11.5 }, svg).textContent = "Epoch 0";
        el("text", { x: (xs + x0) / 2, y: padT + 30, "text-anchor": "middle", fill: C.ink3, "font-size": 10.5 }, svg).textContent = "(reference)";
        el("line", { x1: x0, y1: padT, x2: x0, y2: padT + plotH, stroke: C.axis, "stroke-dasharray": "4,4" }, svg);
        el("line", { x1: xOf(pts[0].rollout), y1: yOf(0), x2: xOf(pts[pts.length - 1].rollout), y2: yOf(0), stroke: C.ink3, "stroke-width": 1 }, svg);
        const x = xOf(split);
        el("line", { x1: x, y1: padT, x2: x, y2: padT + plotH, stroke: C.axis, "stroke-dasharray": "4,4" }, svg);
        el("text", { x: (x0 + x) / 2, y: padT + 14, "text-anchor": "middle", fill: C.ink2, "font-size": 11.5 }, svg).textContent = "Epoch 1";
        el("text", { x: (x + xOf(pts[pts.length - 1].rollout)) / 2, y: padT + 14, "text-anchor": "middle", fill: C.ink2, "font-size": 11.5 }, svg).textContent = "Epoch 2";
      },
      series: [
        { key: "gain_e1", label: "Gain over epoch 1", color: C.sft, se: "gain_e1_se", band: "rgba(87,162,123,0.16)", fmt: gainFmt("gain_e1_se") },
        { key: "gain_e0", label: "Gain over epoch 0", color: C.rl, se: "gain_e0_se", band: "rgba(22,79,54,0.12)", fmt: gainFmt("gain_e0_se") },
      ],
    });
  }

  /* =========================================================
     7. Code Snippets & Copy Buttons
     ========================================================= */
  const SNIPPETS = {
    sglang: `python3 -m sglang.launch_server \\
  --model-path henryen/OriGent-RL \\
  --served-model-name origent-rl \\
  --tp 4 \\
  --context-length 262144 \\
  --reasoning-parser qwen3 \\
  --tool-call-parser qwen3_coder \\
  --host 0.0.0.0 \\
  --port 30000`,
    vllm: `vllm serve henryen/OriGent-RL \\
  --served-model-name origent-rl \\
  --tensor-parallel-size 4 \\
  --max-model-len 262144 \\
  --reasoning-parser qwen3 \\
  --enable-auto-tool-choice \\
  --tool-call-parser qwen3_coder \\
  --host 0.0.0.0 \\
  --port 30000`,
    sft: `# 1. Convert OriGent-SFT-Data shards into Miles canonical SFT inputs (8K reasoning mask, 256K window)
python3 training/sft/render_v3_sft_tokens.py \\
  --input /path/to/OriGent-SFT-Data/trajectories \\
  --tokenizer /path/to/Qwen3.6-35B-A3B \\
  --output-dir ./train_data \\
  --max-reasoning-tokens 8192 \\
  --max-seq-len 262144 \\
  --workers 16

# 2. Launch 3-epoch Miles SFT on 8x8 H100 (849 updates on public interaction shards)
export MILES_DIR=/path/to/patched-miles
export HF_CKPT=/path/to/Qwen3.6-35B-A3B
export TORCH_DIST_CKPT=/path/to/Qwen3.6-35B-A3B_torch_dist
export TRAIN_DATA=./train_data/train.jsonl
export RUN_DIR=./runs/origent-sft
export NUM_ROLLOUT=849
bash training/sft/recipes/train_sft_qwen36_35ba3b.sh`,
    rl: `# 1. Restore RL container images from OriGent-RL-Data/images (OCI 1.1 zstd layout)
python3 oci/oci_images.py restore /path/to/OriGent-RL-Data/images --all

# 2. Start patched Harbor agent servers on CPU nodes (keep 3h agent / 1h verifier timeouts)
export PYTHONPATH="/path/to/origent/training/rl/cpu_runtime:/path/to/origent/evaluation"
export HARBOR_TASKS_DIR="/path/to/OriGent-RL-Data/tasks"
export HARBOR_TIMEOUT_MULTIPLIER=1.0
export HARBOR_VERIFIER_TIMEOUT_SEC=3600
export HARBOR_DISABLE_DOCKER_PRUNE=1
python3 /path/to/patched-harbor/miles_agent_server.py --host 0.0.0.0 --port 18080 --max-concurrent 32 --agent-timeout 10800

# 3. Launch 51-update synchronous online GRPO on 8x8 H100 (TITO + R3 + MoE Router Freeze)
export MILES_DIR=/path/to/patched-miles
export HF_INIT_CKPT=/path/to/origent-sft-hf
export SFT_TORCH_DIST_CKPT=/path/to/origent-sft-dcp
export PROMPT_DATA="/path/to/OriGent-RL-Data/train.jsonl"
export RUN_DIR=./runs/origent-rl-grpo
export NUM_ROLLOUT=51
export AGENT_SERVER_URLS="http://node0:18080,http://node1:18080"
bash training/rl/recipes/train_rl_grpo_qwen36_35ba3b.sh`,
    bibtex: `@article{cui2026origent,
  title   = {OriGent: Post-Training Hardware Engineering Agents through Scalable Environment Synthesis},
  author  = {Fan Cui and Kexing Zhou and Youwei Zhuo},
  journal = {arXiv preprint arXiv:2611.38637},
  year    = {2026},
  url     = {https://arxiv.org/abs/2611.38637}
}`,
  };

  function setupCodeTabs() {
    const codeEl = document.getElementById("quickstart-code");
    const tabs = document.querySelectorAll(".code-tab");
    const copyBtn = document.getElementById("copy-code-btn");
    let activeKey = "sglang";

    function renderCode(k) {
      activeKey = k;
      codeEl.textContent = SNIPPETS[k];
      tabs.forEach((b) => b.classList.toggle("active", b.dataset.tab === k));
    }

    tabs.forEach((b) => b.addEventListener("click", () => renderCode(b.dataset.tab)));
    copyBtn.addEventListener("click", () => {
      navigator.clipboard?.writeText(SNIPPETS[activeKey]).then(() => {
        copyBtn.textContent = "Copied!";
        setTimeout(() => (copyBtn.textContent = "Copy"), 1500);
      });
    });
    renderCode("sglang");
  }

  /* =========================================================
     Wire Interactive Controls & Initialize
     ========================================================= */
  document.querySelectorAll("[data-traj]").forEach((btn) => {
    btn.addEventListener("click", () => {
      trajMode = btn.dataset.traj;
      document.querySelectorAll("[data-traj]").forEach((b) => b.classList.toggle("active", b === btn));
      renderRlTelemetry();
    });
  });

  document.querySelectorAll("[data-rl-stab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      rlStabilityMode = btn.dataset.rlStab;
      document.querySelectorAll("[data-rl-stab]").forEach((b) => b.classList.toggle("active", b === btn));
      renderRlTelemetry();
    });
  });

  document.querySelectorAll("[data-eval-tok]").forEach((btn) => {
    btn.addEventListener("click", () => {
      evalTokMode = btn.dataset.evalTok;
      document.querySelectorAll("[data-eval-tok]").forEach((b) => b.classList.toggle("active", b === btn));
      renderRlTelemetry();
    });
  });

  document.querySelectorAll("[data-infra-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      infraMode = btn.dataset.infraMode;
      document.querySelectorAll("[data-infra-mode]").forEach((b) => b.classList.toggle("active", b === btn));
      renderRlTelemetry();
    });
  });

  renderLeaderboard();
  renderPerRepoChart();
  renderHweRlProgressChart();
  renderEpochSeries();
  renderRlTelemetry();
  renderSftCharts();
  setupCodeTabs();
})();
