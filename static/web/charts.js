/* Small SVG charts for the Business Manager. No libraries, no build step.
 *
 * A chart is a <figure class="chart-card" data-chart="ID"> next to a
 * <script type="application/json" id="ID"> (Django's json_script) holding:
 *   { type: "columns" | "line" | "hbar",
 *     labels: [...],                       // x categories (columns/line)
 *     series: [{ label, values: [...], kind: "bar" | "line" }],
 *     format: "money" | "int" | "pct",
 *     reference: { value, label },          // optional dashed line
 *     rows: [{ label, value, href }]        // hbar only
 *   }
 * Colours follow the series order (blue, orange, aqua) and never cycle.
 * Every chart gets a hover tooltip and a "Show as table" view. Text is
 * inserted with textContent only.
 */
(function () {
  "use strict";

  var COLOURS = ["#257de0", "#f47230", "#00b894"];
  var SVG = "http://www.w3.org/2000/svg";
  var HEIGHT = 230;
  var PAD = { top: 12, right: 12, bottom: 28, left: 52 };

  function fmt(format, value, compact) {
    if (value === null || value === undefined || isNaN(value)) return "—";
    var v = Number(value);
    if (format === "money") {
      var abs = Math.abs(v);
      var digits = compact || abs >= 1000 ? 0 : 2;
      if (compact && abs >= 10000) return (v < 0 ? "−£" : "£") + (abs / 1000).toFixed(0) + "k";
      if (compact && abs >= 1000) return (v < 0 ? "−£" : "£") + (abs / 1000).toFixed(1) + "k";
      return (v < 0 ? "−£" : "£") + abs.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
    }
    if (format === "pct") return v.toFixed(typeof compact === "number" ? compact : compact ? 0 : 1) + "%";
    return Math.round(v).toLocaleString("en-GB");
  }

  function el(tag, attrs, parent) {
    var node = document.createElementNS(SVG, tag);
    for (var key in attrs) node.setAttribute(key, attrs[key]);
    if (parent) parent.appendChild(node);
    return node;
  }

  function html(tag, cls, parent, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    if (parent) parent.appendChild(node);
    return node;
  }

  function niceStep(span, count) {
    var raw = span / Math.max(count, 1);
    var mag = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    var norm = raw / mag;
    var step = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10;
    return step * mag;
  }

  function scaleFor(values, reference) {
    var min = 0, max = 0;
    values.forEach(function (v) { if (v !== null && !isNaN(v)) { min = Math.min(min, v); max = Math.max(max, v); } });
    if (reference !== undefined && reference !== null) max = Math.max(max, reference);
    if (max === min) max = min + 1;
    var step = niceStep(max - min, 4);
    var lo = Math.floor(min / step) * step;
    var hi = Math.ceil(max / step) * step;
    var ticks = [];
    for (var t = lo; t <= hi + step / 2; t += step) ticks.push(Math.round(t * 100) / 100);
    return { lo: lo, hi: hi, ticks: ticks };
  }

  /* A bar whose data end (away from zero) has 4px rounded corners. */
  function barPath(x, y0, y1, w) {
    var top = Math.min(y0, y1), bottom = Math.max(y0, y1), h = bottom - top;
    var r = Math.min(4, w / 2, h);
    if (h <= 0) return "";
    if (y1 <= y0) {
      return "M" + x + "," + bottom + "V" + (top + r) + "Q" + x + "," + top + " " + (x + r) + "," + top +
        "H" + (x + w - r) + "Q" + (x + w) + "," + top + " " + (x + w) + "," + (top + r) + "V" + bottom + "Z";
    }
    return "M" + x + "," + top + "V" + (bottom - r) + "Q" + x + "," + bottom + " " + (x + r) + "," + bottom +
      "H" + (x + w - r) + "Q" + (x + w) + "," + bottom + " " + (x + w) + "," + (bottom - r) + "V" + top + "Z";
  }

  function legend(figure, series) {
    if (series.length < 2) return;
    var box = html("div", "chart-legend", null);
    series.forEach(function (s, i) {
      var key = html("span", "key", box);
      var sw = html("i", "swatch" + (s.kind === "line" ? " line" : ""), key);
      sw.style.background = COLOURS[i];
      key.appendChild(document.createTextNode(s.label));
    });
    figure.insertBefore(box, figure.querySelector(".chart-body"));
  }

  function tableView(figure, spec) {
    var details = html("details", "chart-table", figure);
    html("summary", "", details, "Show as table");
    var wrap = html("div", "table-wrap", details);
    var table = html("table", "", wrap);
    var head = html("tr", "", html("thead", "", table));
    var body = html("tbody", "", table);
    if (spec.type === "hbar") {
      html("th", "", head, spec.rowLabel || "");
      html("th", "num", head, spec.valueLabel || "Value");
      spec.rows.forEach(function (row) {
        var tr = html("tr", "", body);
        html("td", "", tr, row.label);
        html("td", "num", tr, fmt(spec.format, row.value));
      });
      return;
    }
    html("th", "", head, spec.xLabel || "");
    spec.series.forEach(function (s) { html("th", "num", head, s.label); });
    spec.labels.forEach(function (label, i) {
      var tr = html("tr", "", body);
      html("td", "", tr, label);
      spec.series.forEach(function (s) { html("td", "num", tr, fmt(spec.format, s.values[i])); });
    });
  }

  function tooltip(body) {
    var tip = html("div", "chart-tip", body);
    return {
      show: function (title, rows, x, y) {
        tip.replaceChildren();
        html("strong", "", tip, title);
        rows.forEach(function (r) {
          var row = html("div", "row", tip);
          if (r.colour) {
            var sw = html("i", "swatch" + (r.line ? " line" : ""), row);
            sw.style.background = r.colour;
          }
          row.appendChild(document.createTextNode(r.label));
          html("b", "", row, r.value);
        });
        tip.style.display = "block";
        var bw = body.clientWidth, tw = tip.offsetWidth;
        var left = Math.min(Math.max(x - tw / 2, 0), bw - tw);
        tip.style.left = left + "px";
        tip.style.top = Math.max(y - tip.offsetHeight - 10, -10) + "px";
      },
      hide: function () { tip.style.display = "none"; }
    };
  }

  function xLabelEvery(count, plotWidth) {
    var minGap = 44;
    return Math.max(1, Math.ceil(count / Math.max(1, Math.floor(plotWidth / minGap))));
  }

  function shortLabel(label) {
    // "Oct 2026" -> "Oct"; January keeps its year so the axis is anchored.
    var parts = String(label).split(" ");
    if (parts.length === 2 && /^\d{4}$/.test(parts[1])) return parts[0] === "Jan" ? "Jan " + parts[1].slice(2) : parts[0];
    return label;
  }

  function axes(svg, scale, y, width, plotW, format) {
    // Enough decimals that neighbouring ticks never print the same label.
    var step = scale.ticks.length > 1 ? Math.abs(scale.ticks[1] - scale.ticks[0]) : 1;
    var decimals = format === "pct" ? Math.max(0, Math.min(2, Math.ceil(-Math.log10(step)))) : true;
    scale.ticks.forEach(function (t) {
      var yy = y(t);
      el("line", { x1: PAD.left, x2: width - PAD.right, y1: yy, y2: yy, stroke: t === 0 ? "#c2c2c2" : "#e7e7e7", "stroke-width": 1 }, svg);
      var text = el("text", { x: PAD.left - 8, y: yy + 4, "text-anchor": "end" }, svg);
      text.textContent = fmt(format, t, decimals);
    });
  }

  function drawColumnsOrLine(figure, spec) {
    var body = figure.querySelector(".chart-body");
    var tip = tooltip(body);
    var n = spec.labels.length;

    function draw() {
      body.querySelectorAll("svg").forEach(function (s) { s.remove(); });
      var width = Math.max(body.clientWidth, 280);
      var plotW = width - PAD.left - PAD.right;
      var plotH = HEIGHT - PAD.top - PAD.bottom;
      var all = [];
      spec.series.forEach(function (s) { all = all.concat(s.values); });
      var ref = spec.reference ? spec.reference.value : null;
      var scale = scaleFor(all, ref);
      var y = function (v) { return PAD.top + plotH - ((v - scale.lo) / (scale.hi - scale.lo)) * plotH; };
      var band = plotW / n;
      var cx = function (i) { return PAD.left + band * i + band / 2; };

      var svg = el("svg", { viewBox: "0 0 " + width + " " + HEIGHT, role: "img", "aria-label": figure.getAttribute("aria-label") || "Chart" });
      body.insertBefore(svg, body.firstChild);
      axes(svg, scale, y, width, plotW, spec.format);

      var every = xLabelEvery(n, plotW);
      spec.labels.forEach(function (label, i) {
        if (i % every !== 0 && i !== n - 1) return;
        var t = el("text", { x: cx(i), y: HEIGHT - 8, "text-anchor": "middle" }, svg);
        t.textContent = shortLabel(label);
      });

      var bars = spec.series.map(function (s, i) { return { s: s, i: i }; }).filter(function (o) { return (o.s.kind || (spec.type === "line" ? "line" : "bar")) === "bar"; });
      var lines = spec.series.map(function (s, i) { return { s: s, i: i }; }).filter(function (o) { return (o.s.kind || (spec.type === "line" ? "line" : "bar")) === "line"; });

      var gap = 2;
      var barW = Math.min(24, Math.max(3, (band * 0.72 - gap * (bars.length - 1)) / Math.max(bars.length, 1)));
      var groupW = barW * bars.length + gap * (bars.length - 1);
      bars.forEach(function (o, k) {
        o.s.values.forEach(function (v, i) {
          if (v === null || v === undefined) return;
          var x = cx(i) - groupW / 2 + k * (barW + gap);
          var d = barPath(x, y(0), y(v), barW);
          if (d) el("path", { d: d, fill: COLOURS[o.i] }, svg);
        });
      });

      var crosshair = el("line", { x1: 0, x2: 0, y1: PAD.top, y2: PAD.top + plotH, stroke: "#c2c2c2", "stroke-width": 1, visibility: "hidden" }, svg);
      var markers = [];
      lines.forEach(function (o) {
        var pts = [];
        o.s.values.forEach(function (v, i) { if (v !== null && v !== undefined) pts.push([cx(i), y(v)]); });
        if (!pts.length) return;
        if (lines.length === 1 && bars.length === 0) {
          var area = "M" + pts[0][0] + "," + y(Math.max(scale.lo, 0)) + pts.map(function (p) { return "L" + p[0] + "," + p[1]; }).join("") + "L" + pts[pts.length - 1][0] + "," + y(Math.max(scale.lo, 0)) + "Z";
          el("path", { d: area, fill: COLOURS[o.i], "fill-opacity": 0.1 }, svg);
        }
        el("path", { d: "M" + pts.map(function (p) { return p[0] + "," + p[1]; }).join("L"), fill: "none", stroke: COLOURS[o.i], "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
        if (pts.length <= 1) el("circle", { cx: pts[0][0], cy: pts[0][1], r: 4, fill: COLOURS[o.i] }, svg);
        markers.push({ o: o, dot: el("circle", { r: 4.5, fill: COLOURS[o.i], stroke: "#fff", "stroke-width": 2, visibility: "hidden" }, svg) });
      });

      if (spec.reference) {
        var ry = y(spec.reference.value);
        el("line", { x1: PAD.left, x2: width - PAD.right, y1: ry, y2: ry, stroke: "#666", "stroke-width": 1.5, "stroke-dasharray": "5 4" }, svg);
        var rt = el("text", { x: width - PAD.right, y: ry - 5, "text-anchor": "end" }, svg);
        rt.textContent = spec.reference.label + " " + fmt(spec.format, spec.reference.value);
      }

      var hit = el("rect", { x: PAD.left, y: PAD.top, width: plotW, height: plotH, fill: "transparent" }, svg);
      function move(evt) {
        var rect = svg.getBoundingClientRect();
        var scaleX = width / rect.width;
        var px = (evt.clientX - rect.left) * scaleX;
        var i = Math.min(n - 1, Math.max(0, Math.floor((px - PAD.left) / band)));
        crosshair.setAttribute("x1", cx(i)); crosshair.setAttribute("x2", cx(i));
        crosshair.setAttribute("visibility", lines.length ? "visible" : "hidden");
        markers.forEach(function (m) {
          var v = m.o.s.values[i];
          if (v === null || v === undefined) { m.dot.setAttribute("visibility", "hidden"); return; }
          m.dot.setAttribute("cx", cx(i)); m.dot.setAttribute("cy", y(v)); m.dot.setAttribute("visibility", "visible");
        });
        var rows = spec.series.map(function (s, k) {
          return { label: s.label, value: fmt(spec.format, s.values[i]), colour: spec.series.length > 1 ? COLOURS[k] : null, line: (s.kind || (spec.type === "line" ? "line" : "bar")) === "line" };
        });
        var top = Math.min.apply(null, spec.series.map(function (s) { var v = s.values[i]; return v === null || v === undefined ? PAD.top + plotH : y(Math.max(v, 0)); }));
        tip.show(spec.labels[i], rows, cx(i) / scaleX, top / scaleX);
      }
      function leave() {
        tip.hide(); crosshair.setAttribute("visibility", "hidden");
        markers.forEach(function (m) { m.dot.setAttribute("visibility", "hidden"); });
      }
      hit.addEventListener("mousemove", move);
      hit.addEventListener("mouseleave", leave);
      hit.addEventListener("touchstart", function (e) { move(e.touches[0]); }, { passive: true });
    }

    draw();
    var last = body.clientWidth;
    if (window.ResizeObserver) {
      new ResizeObserver(function () { if (Math.abs(body.clientWidth - last) > 4) { last = body.clientWidth; draw(); } }).observe(body);
    }
  }

  function drawHbar(figure, spec) {
    var body = figure.querySelector(".chart-body");
    var tip = tooltip(body);
    var values = spec.rows.map(function (r) { return r.value; });
    var ref = spec.reference ? spec.reference.value : null;
    var max = Math.max.apply(null, values.concat([ref || 0, 0]));
    if (max <= 0) max = 1;
    var box = html("div", "hbars", body);
    spec.rows.forEach(function (row) {
      var line = html("div", "hbar-row", box);
      var name = html("div", "name", line);
      if (row.href) {
        var a = html("a", "", name, row.label);
        a.href = row.href;
      } else {
        name.textContent = row.label;
      }
      name.title = row.label;
      var track = html("div", "track", line);
      var fill = html("div", "fill", track);
      fill.style.width = Math.max(0, (row.value / max) * 100) + "%";
      if (row.muted) fill.style.background = "#c2c2c2";
      html("div", "val", line, fmt(spec.format, row.value));
      track.addEventListener("mousemove", function (e) {
        var r = body.getBoundingClientRect();
        var rows = [{ label: spec.valueLabel || "Value", value: fmt(spec.format, row.value) }];
        (row.extra || []).forEach(function (x) { rows.push({ label: x[0], value: x[1] }); });
        tip.show(row.label, rows, e.clientX - r.left, track.getBoundingClientRect().top - r.top);
      });
      track.addEventListener("mouseleave", tip.hide);
    });
    if (ref !== null) {
      var first = box.querySelector(".track");
      if (first) {
        var refLine = html("div", "hbar-ref", box);
        var place = function () {
          var b = box.getBoundingClientRect(), t = first.getBoundingClientRect();
          refLine.style.left = (t.left - b.left + (ref / max) * t.width) + "px";
        };
        html("span", "", refLine, spec.reference.label + " " + fmt(spec.format, ref, true));
        place();
        window.addEventListener("resize", place);
      }
    }
  }

  function render(figure) {
    var source = document.getElementById(figure.getAttribute("data-chart"));
    if (!source) return;
    var spec;
    try { spec = JSON.parse(source.textContent); } catch (e) { return; }
    if (!figure.querySelector(".chart-body")) html("div", "chart-body", figure);
    if (spec.type === "hbar") {
      if (!spec.rows || !spec.rows.length) return;
      drawHbar(figure, spec);
    } else {
      if (!spec.labels || !spec.labels.length) return;
      legend(figure, spec.series);
      drawColumnsOrLine(figure, spec);
    }
    if (spec.table !== false) tableView(figure, spec);
  }

  // "Done" ticks on a review list. Kept in this browser only: the real proof
  // is the product dropping off the list after the next update from Shopify.
  function reviewList(list) {
    var store = "staylit-done";
    var done = {};
    try { done = JSON.parse(localStorage.getItem(store) || "{}"); } catch (e) { done = {}; }
    var boxes = list.querySelectorAll("input[data-done-key]");
    var counter = document.querySelector("[data-done-count]");
    var bar = document.querySelector("[data-done-bar]");
    function refresh() {
      var n = 0;
      boxes.forEach(function (box) {
        var item = box.closest("[data-review-item]");
        if (item) item.classList.toggle("done", box.checked);
        if (box.checked) n++;
      });
      if (counter) counter.textContent = n + " of " + boxes.length + " done";
      if (bar) bar.style.width = (boxes.length ? (n / boxes.length) * 100 : 0) + "%";
    }
    boxes.forEach(function (box) {
      box.checked = !!done[box.getAttribute("data-done-key")];
      box.addEventListener("change", function () {
        var key = box.getAttribute("data-done-key");
        if (box.checked) done[key] = 1; else delete done[key];
        try { localStorage.setItem(store, JSON.stringify(done)); } catch (e) { /* private mode */ }
        refresh();
      });
    });
    refresh();
  }

  function init() {
    document.querySelectorAll("figure[data-chart]").forEach(render);
    document.querySelectorAll("[data-review-list]").forEach(reviewList);
    document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
      select.addEventListener("change", function () { select.form.submit(); });
    });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
