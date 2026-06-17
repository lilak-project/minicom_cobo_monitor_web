#!/usr/bin/env python3
"""Serve a live web view of CoBo rate CSV files."""

from __future__ import annotations

import argparse
import csv
import json
import mimetypes
import re
import subprocess
import sys
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT_DIR = Path(__file__).resolve().parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 8090
DEFAULT_ROWS = 20
MAX_ROWS = 300
LOGGER_PROCESSES: dict[str, subprocess.Popen[bytes]] = {}
LOGGER_LOCK = threading.Lock()
CURRENT_RUN = ""

INDEX_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>CoBo Rate Monitor</title>
  <style>
    :root {
      color-scheme: light dark;
      --bg: #f5f7fa;
      --panel: #ffffff;
      --text: #101418;
      --muted: #65717f;
      --border: #d7dde5;
      --accent: #0b6bcb;
      --good: #137333;
      --warn: #9a6700;
      --shadow: 0 1px 4px rgba(16, 20, 24, 0.08);
    }

    @media (prefers-color-scheme: dark) {
      :root {
        --bg: #111418;
        --panel: #1a1f25;
        --text: #edf1f5;
        --muted: #9aa7b4;
        --border: #303842;
        --accent: #72a7ff;
        --good: #7bd88f;
        --warn: #ffd166;
        --shadow: none;
      }
    }

    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      background: var(--bg);
      color: var(--text);
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      padding: 18px 24px;
      border-bottom: 1px solid var(--border);
      background: var(--panel);
      position: sticky;
      top: 0;
      z-index: 1;
    }
    h1 {
      margin: 0;
      font-size: 22px;
      font-weight: 700;
    }
    .status {
      display: flex;
      align-items: center;
      gap: 8px;
      color: var(--muted);
      font-size: 14px;
      white-space: nowrap;
    }
    .header-actions {
      display: flex;
      align-items: center;
      gap: 12px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }
    .dot {
      width: 10px;
      height: 10px;
      border-radius: 50%;
      background: var(--warn);
    }
    .dot.live { background: var(--good); }
    main {
      width: min(1180px, calc(100vw - 32px));
      margin: 20px auto 40px;
    }
    .toolbar {
      display: flex;
      gap: 12px;
      align-items: center;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }
    select, input, button {
      min-height: 36px;
      border: 1px solid var(--border);
      background: var(--panel);
      color: var(--text);
      border-radius: 6px;
      padding: 0 10px;
      font: inherit;
    }
    input {
      width: 110px;
    }
    button {
      cursor: pointer;
      color: var(--accent);
      font-weight: 600;
    }
    button.disconnect {
      color: #b3261e;
    }
    button.danger {
      color: #b3261e;
      border-color: color-mix(in srgb, #b3261e, var(--border) 45%);
    }
    button:disabled {
      cursor: not-allowed;
      color: var(--muted);
      opacity: 0.65;
    }
    .devices {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      margin-bottom: 16px;
      box-shadow: var(--shadow);
    }
    .devices-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 10px;
    }
    .devices-title {
      font-size: 14px;
      font-weight: 700;
    }
    .device-list {
      display: grid;
      gap: 8px;
    }
    .device-row {
      display: grid;
      grid-template-columns: minmax(140px, 1fr) auto auto;
      align-items: center;
      gap: 10px;
      border-top: 1px solid var(--border);
      padding-top: 8px;
    }
    .device-name {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      overflow-wrap: anywhere;
    }
    .badge {
      color: var(--muted);
      font-size: 13px;
      white-space: nowrap;
    }
    .monitor-sections {
      display: grid;
      gap: 18px;
    }
    .monitor-section {
      border-top: 1px solid var(--border);
      padding-top: 16px;
    }
    .together-section {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px;
      box-shadow: var(--shadow);
    }
    .section-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin-bottom: 12px;
    }
    .section-title {
      margin: 0;
      font-size: 18px;
      font-weight: 700;
    }
    .section-subtitle {
      color: var(--muted);
      font-size: 13px;
      overflow-wrap: anywhere;
    }
    .together-boards {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .device-board {
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      background: color-mix(in srgb, var(--panel), var(--bg) 25%);
      min-width: 0;
    }
    .board-head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      margin-bottom: 10px;
      font-size: 13px;
      color: var(--muted);
    }
    .board-title {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 700;
      color: var(--text);
      overflow-wrap: anywhere;
    }
    .mini-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px;
    }
    .mini-label {
      color: var(--muted);
      font-size: 13px;
      margin-bottom: 4px;
    }
    .mini-value {
      font-size: 28px;
      font-weight: 700;
      overflow-wrap: anywhere;
      line-height: 1.05;
    }
    .intr-value {
      color: var(--accent);
    }
    .mean-value {
      color: #7c3aed;
    }
    .total-value {
      color: var(--good);
    }
    .legend {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      align-items: center;
    }
    .legend-item {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      color: var(--muted);
      font-size: 13px;
    }
    .legend-swatch {
      width: 12px;
      height: 12px;
      border-radius: 3px;
      display: inline-block;
    }
    .cards {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px;
      box-shadow: var(--shadow);
      min-width: 0;
    }
    .label {
      color: var(--muted);
      font-size: 13px;
      margin-bottom: 8px;
    }
    .value {
      font-size: 26px;
      font-weight: 700;
      overflow-wrap: anywhere;
    }
    .unit {
      color: var(--muted);
      font-size: 14px;
      font-weight: 500;
    }
    .raw {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px 14px;
      margin-bottom: 16px;
      overflow: auto;
      box-shadow: var(--shadow);
    }
    code {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 13px;
      white-space: pre;
    }
    .chart-wrap {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      margin-bottom: 16px;
      box-shadow: var(--shadow);
    }
    .chart-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      color: var(--muted);
      font-size: 13px;
      margin-bottom: 8px;
    }
    canvas {
      display: block;
      width: 100%;
      height: 260px;
    }
    .table-wrap {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      overflow: auto;
      box-shadow: var(--shadow);
    }
    table {
      border-collapse: collapse;
      width: 100%;
      min-width: 880px;
    }
    th, td {
      border-bottom: 1px solid var(--border);
      padding: 9px 10px;
      text-align: right;
      font-size: 14px;
      white-space: nowrap;
    }
    th {
      color: var(--muted);
      font-weight: 700;
      background: color-mix(in srgb, var(--panel), var(--bg) 45%);
      position: sticky;
      top: 0;
    }
    th:first-child, td:first-child,
    th:last-child, td:last-child {
      text-align: left;
    }
    tr:last-child td { border-bottom: 0; }
    .empty {
      color: var(--muted);
      padding: 24px;
      text-align: center;
    }
    @media (max-width: 760px) {
      header { align-items: flex-start; flex-direction: column; }
      main { width: min(100vw - 20px, 1180px); margin-top: 12px; }
      .cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }
      .value { font-size: 22px; }
      .device-row { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
  <header>
    <h1>CoBo Rate Monitor</h1>
    <div class="header-actions">
      <button id="stopService" class="danger" type="button">Stop Web Service</button>
      <div class="status"><span id="dot" class="dot"></span><span id="status">Connecting</span></div>
    </div>
  </header>
  <main>
    <div class="toolbar">
      <label for="limit">Rows</label>
      <select id="limit">
        <option value="5">5</option>
        <option value="10">10</option>
        <option value="20" selected>20</option>
        <option value="50">50</option>
        <option value="100">100</option>
        <option value="300">300</option>
      </select>
      <label for="runInput">Run</label>
      <input id="runInput" type="text" inputmode="text" placeholder="none">
      <button id="applyRun" type="button">Apply</button>
      <button id="refresh" type="button">Refresh</button>
    </div>
    <section class="devices">
      <div class="devices-head">
        <div class="devices-title">Serial Devices</div>
        <button id="refreshDevices" type="button">Scan</button>
      </div>
      <div id="deviceList" class="device-list"><div class="badge">Scanning</div></div>
    </section>
    <div id="sections" class="monitor-sections"></div>
  </main>
  <script>
    const limitSelect = document.getElementById("limit");
    const runInput = document.getElementById("runInput");
    const applyRunButton = document.getElementById("applyRun");
    const statusEl = document.getElementById("status");
    const dotEl = document.getElementById("dot");
    const deviceListEl = document.getElementById("deviceList");
    const sectionsEl = document.getElementById("sections");
    const selected = { limit: "20", run: "" };

    function fmtNumber(value, digits = 1) {
      const number = Number(value);
      return Number.isFinite(number) ? number.toFixed(digits) : "-";
    }

    function escapeHtml(value) {
      return String(value ?? "")
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;")
        .replaceAll("'", "&#39;");
    }

    function setStatus(text, live) {
      statusEl.textContent = text;
      dotEl.classList.toggle("live", Boolean(live));
    }

    function drawIntrChart(canvas, rangeEl, rows) {
      const ctx = canvas.getContext("2d");
      const rect = canvas.getBoundingClientRect();
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.floor(rect.width * ratio));
      canvas.height = Math.max(1, Math.floor(rect.height * ratio));
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, rect.width, rect.height);

      const styles = getComputedStyle(document.documentElement);
      const textColor = styles.getPropertyValue("--muted").trim();
      const lineColor = styles.getPropertyValue("--accent").trim();
      const borderColor = styles.getPropertyValue("--border").trim();
      const points = rows
        .map(row => ({
          x: Number(row.run_time_seconds),
          y: Number(row.intr_per_s),
          label: row.run_time || row.timestamp_utc || ""
        }))
        .filter(point => Number.isFinite(point.x) && Number.isFinite(point.y));

      const pad = { left: 70, right: 18, top: 18, bottom: 42 };
      const width = rect.width - pad.left - pad.right;
      const height = rect.height - pad.top - pad.bottom;
      ctx.font = "16px system-ui, sans-serif";
      ctx.strokeStyle = borderColor;
      ctx.fillStyle = textColor;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, pad.top);
      ctx.lineTo(pad.left, pad.top + height);
      ctx.lineTo(pad.left + width, pad.top + height);
      ctx.stroke();

      if (points.length < 2) {
        rangeEl.textContent = "Need at least 2 samples";
        ctx.fillText("Waiting for enough samples", pad.left + 12, pad.top + 30);
        return;
      }

      const xMin = Math.min(...points.map(point => point.x));
      const xMax = Math.max(...points.map(point => point.x));
      const yMaxRaw = Math.max(...points.map(point => point.y));
      const yMax = yMaxRaw > 0 ? yMaxRaw * 1.1 : 1;
      const xSpan = Math.max(1, xMax - xMin);

      function xScale(value) {
        return pad.left + ((value - xMin) / xSpan) * width;
      }
      function yScale(value) {
        return pad.top + height - (value / yMax) * height;
      }

      ctx.strokeStyle = borderColor;
      ctx.fillStyle = textColor;
      for (let i = 0; i <= 4; i += 1) {
        const yValue = (yMax / 4) * i;
        const y = yScale(yValue);
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(pad.left + width, y);
        ctx.stroke();
        ctx.fillText(Math.round(yValue).toString(), 10, y + 6);
      }

      ctx.strokeStyle = lineColor;
      ctx.lineWidth = 2;
      ctx.beginPath();
      points.forEach((point, index) => {
        const x = xScale(point.x);
        const y = yScale(point.y);
        if (index === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      ctx.fillStyle = lineColor;
      for (const point of points) {
        ctx.beginPath();
        ctx.arc(xScale(point.x), yScale(point.y), 3, 0, Math.PI * 2);
        ctx.fill();
      }

      const first = points[0].label;
      const last = points[points.length - 1].label;
      rangeEl.textContent = `${first} to ${last}`;
      ctx.fillStyle = textColor;
      ctx.fillText(first, pad.left, rect.height - 12);
      const lastWidth = ctx.measureText(last).width;
      ctx.fillText(last, pad.left + width - lastWidth, rect.height - 12);
    }

    const seriesColors = ["#0b6bcb", "#137333", "#c2410c", "#7c3aed", "#0891b2", "#be123c", "#4d7c0f", "#9333ea"];

    function pointsForRows(rows) {
      return (rows || [])
        .map(row => ({
          x: Number(row.run_time_seconds),
          y: Number(row.intr_per_s),
          label: row.run_time || row.timestamp_utc || ""
        }))
        .filter(point => Number.isFinite(point.x) && Number.isFinite(point.y));
    }

    function drawTogetherChart(canvas, rangeEl, series) {
      const ctx = canvas.getContext("2d");
      const rect = canvas.getBoundingClientRect();
      const ratio = window.devicePixelRatio || 1;
      canvas.width = Math.max(1, Math.floor(rect.width * ratio));
      canvas.height = Math.max(1, Math.floor(rect.height * ratio));
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
      ctx.clearRect(0, 0, rect.width, rect.height);

      const styles = getComputedStyle(document.documentElement);
      const textColor = styles.getPropertyValue("--muted").trim();
      const borderColor = styles.getPropertyValue("--border").trim();
      const allPoints = series.flatMap(item => item.points);
      const pad = { left: 70, right: 18, top: 18, bottom: 42 };
      const width = rect.width - pad.left - pad.right;
      const height = rect.height - pad.top - pad.bottom;

      ctx.font = "16px system-ui, sans-serif";
      ctx.strokeStyle = borderColor;
      ctx.fillStyle = textColor;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.left, pad.top);
      ctx.lineTo(pad.left, pad.top + height);
      ctx.lineTo(pad.left + width, pad.top + height);
      ctx.stroke();

      if (allPoints.length < 2) {
        rangeEl.textContent = "Need at least 2 samples";
        ctx.fillText("Waiting for enough samples", pad.left + 12, pad.top + 30);
        return;
      }

      const xMin = Math.min(...allPoints.map(point => point.x));
      const xMax = Math.max(...allPoints.map(point => point.x));
      const yMaxRaw = Math.max(...allPoints.map(point => point.y));
      const yMax = yMaxRaw > 0 ? yMaxRaw * 1.1 : 1;
      const xSpan = Math.max(1, xMax - xMin);

      function xScale(value) {
        return pad.left + ((value - xMin) / xSpan) * width;
      }
      function yScale(value) {
        return pad.top + height - (value / yMax) * height;
      }

      ctx.strokeStyle = borderColor;
      ctx.fillStyle = textColor;
      for (let i = 0; i <= 4; i += 1) {
        const yValue = (yMax / 4) * i;
        const y = yScale(yValue);
        ctx.beginPath();
        ctx.moveTo(pad.left, y);
        ctx.lineTo(pad.left + width, y);
        ctx.stroke();
        ctx.fillText(Math.round(yValue).toString(), 10, y + 6);
      }

      series.forEach((item, index) => {
        if (item.points.length < 2) return;
        const color = seriesColors[index % seriesColors.length];
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.beginPath();
        item.points.forEach((point, pointIndex) => {
          const x = xScale(point.x);
          const y = yScale(point.y);
          if (pointIndex === 0) ctx.moveTo(x, y);
          else ctx.lineTo(x, y);
        });
        ctx.stroke();
      });

      const first = allPoints.reduce((min, point) => point.x < min.x ? point : min, allPoints[0]);
      const last = allPoints.reduce((max, point) => point.x > max.x ? point : max, allPoints[0]);
      rangeEl.textContent = `${first.label} to ${last.label}`;
      ctx.fillStyle = textColor;
      ctx.fillText(first.label, pad.left, rect.height - 12);
      const lastWidth = ctx.measureText(last.label).width;
      ctx.fillText(last.label, pad.left + width - lastWidth, rect.height - 12);
    }

    async function loadDeviceData(file) {
      const params = new URLSearchParams();
      params.set("file", file);
      params.set("limit", selected.limit || limitSelect.value || "20");
      const res = await fetch(`/api/data?${params.toString()}`, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    }

    function emptyRowsHtml() {
      return '<tr><td class="empty" colspan="7">No data yet</td></tr>';
    }

    function rowsHtml(rows) {
      if (!rows.length) return emptyRowsHtml();
      return rows.slice().reverse().map(row => `
        <tr>
          <td>${escapeHtml(row.timestamp_utc)}</td>
          <td>${fmtNumber(row.mbps)}</td>
          <td>${fmtNumber(row.intr_per_s)}</td>
          <td>${Number(row.total_intr || 0).toLocaleString()}</td>
          <td>${fmtNumber(row.mem_occupied_pct, 2)}</td>
          <td>${escapeHtml(row.run_time)}</td>
          <td>${escapeHtml(row.raw_line)}</td>
        </tr>
      `).join("");
    }

    function metricValues(payload) {
      const rows = payload.rows || [];
      const latest = payload.latest;
      const intrValues = rows.map(row => Number(row.intr_per_s)).filter(Number.isFinite);
      const meanIntr = intrValues.length
        ? intrValues.reduce((sum, value) => sum + value, 0) / intrValues.length
        : NaN;
      const latestTime = latest ? Date.parse(latest.timestamp_utc) : NaN;
      const ageSeconds = Number.isFinite(latestTime)
        ? Math.max(0, Math.round((Date.now() - latestTime) / 1000))
        : NaN;
      return { rows, latest, meanIntr, ageSeconds };
    }

    function deviceBoardHtml(item, index) {
      const { latest, meanIntr, ageSeconds } = metricValues(item.payload);
      const color = seriesColors[index % seriesColors.length];
      return `
        <div class="device-board">
          <div class="board-head">
            <span class="board-title">${escapeHtml(item.device.device)}</span>
            <span class="legend-item"><span class="legend-swatch" style="background:${color}"></span>${escapeHtml(item.device.csv || "")}</span>
          </div>
          <div class="mini-grid">
            <div><div class="mini-label">Mb/s</div><div class="mini-value">${latest ? fmtNumber(latest.mbps) : "-"}</div></div>
            <div><div class="mini-label">intr/s</div><div class="mini-value intr-value">${latest ? fmtNumber(latest.intr_per_s) : "-"}</div></div>
            <div><div class="mini-label">Mean</div><div class="mini-value mean-value">${fmtNumber(meanIntr)}</div></div>
            <div><div class="mini-label">Total intr.</div><div class="mini-value total-value">${latest ? Number(latest.total_intr || 0).toLocaleString() : "-"}</div></div>
            <div><div class="mini-label">Run Time</div><div class="mini-value">${latest ? escapeHtml(latest.run_time || "-") : "-"}</div></div>
            <div><div class="mini-label">Last Age</div><div class="mini-value">${Number.isFinite(ageSeconds) ? String(ageSeconds) : "-"} <span class="unit">s</span></div></div>
          </div>
        </div>
      `;
    }

    function togetherHtml(payloads) {
      const legend = payloads.map((item, index) => `
        <span class="legend-item">
          <span class="legend-swatch" style="background:${seriesColors[index % seriesColors.length]}"></span>
          ${escapeHtml(item.device.device)}
        </span>
      `).join("");
      return `
        <section class="together-section">
          <div class="section-head">
            <h2 class="section-title">Together</h2>
            <div class="section-subtitle">${payloads.length} connected device${payloads.length === 1 ? "" : "s"}</div>
          </div>
          <div class="together-boards">
            ${payloads.map(deviceBoardHtml).join("")}
          </div>
          <div class="chart-wrap">
            <div class="chart-head">
              <span>intr/s over time</span>
              <span class="chart-range">-</span>
            </div>
            <div class="legend">${legend}</div>
            <canvas></canvas>
          </div>
        </section>
      `;
    }

    function sectionHtml(device, payload) {
      const { rows, latest, meanIntr, ageSeconds } = metricValues(payload);
      const title = device.device;
      const subtitle = device.csv || payload.file || "";
      const rawLine = latest ? latest.raw_line || "" : "Waiting for data";
      return `
        <section class="monitor-section" data-device="${escapeHtml(device.device)}">
          <div class="section-head">
            <h2 class="section-title">${escapeHtml(title)}</h2>
            <div class="section-subtitle">${escapeHtml(subtitle)}</div>
          </div>
          <div class="cards">
            <div class="card"><div class="label">Mb/s</div><div class="value"><span>${latest ? fmtNumber(latest.mbps) : "-"}</span> <span class="unit">Mb/s</span></div></div>
            <div class="card"><div class="label">Interrupt Rate</div><div class="value intr-value"><span>${latest ? fmtNumber(latest.intr_per_s) : "-"}</span> <span class="unit">intr/s</span></div></div>
            <div class="card"><div class="label">Mean Interrupt Rate</div><div class="value mean-value"><span>${fmtNumber(meanIntr)}</span> <span class="unit">intr/s</span></div></div>
            <div class="card"><div class="label">Total Interrupts</div><div class="value total-value">${latest ? Number(latest.total_intr || 0).toLocaleString() : "-"}</div></div>
            <div class="card"><div class="label">Run Time</div><div class="value">${latest ? escapeHtml(latest.run_time || "-") : "-"}</div></div>
            <div class="card"><div class="label">Last Sample Age</div><div class="value"><span>${Number.isFinite(ageSeconds) ? String(ageSeconds) : "-"}</span> <span class="unit">s</span></div></div>
          </div>
          <div class="raw"><code>${escapeHtml(rawLine)}</code></div>
          <div class="chart-wrap">
            <div class="chart-head">
              <span>intr/s over time</span>
              <span class="chart-range">-</span>
            </div>
            <canvas></canvas>
          </div>
          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Timestamp UTC</th>
                  <th>Mb/s</th>
                  <th>intr/s</th>
                  <th>Total intr.</th>
                  <th>Mem %</th>
                  <th>Run time</th>
                  <th>Raw line</th>
                </tr>
              </thead>
              <tbody>${rowsHtml(rows)}</tbody>
            </table>
          </div>
        </section>
      `;
    }

    async function deviceAction(action, device) {
      const res = await fetch(`/api/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device })
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.error || `HTTP ${res.status}`);
      }
      const devices = await loadDevices();
      await loadSections(devices);
    }

    async function loadDevices() {
      const res = await fetch("/api/devices", { cache: "no-store" });
      const payload = await res.json();
      const devices = payload.devices || [];
      if (!devices.length) {
        deviceListEl.innerHTML = '<div class="badge">No /dev/ttyUSB* devices found. Connect one, then press Scan.</div>';
        return devices;
      }

      deviceListEl.innerHTML = devices.map(device => {
        const action = device.connected ? "disconnect" : "connect";
        const label = device.connected ? "Disconnect" : "Connect";
        const className = device.connected ? "disconnect" : "";
        const badge = device.connected ? "connected" : "available";
        return `
          <div class="device-row">
            <div class="device-name">${escapeHtml(device.device)}</div>
            <div class="badge">${badge}</div>
            <button class="${className}" type="button" data-action="${action}" data-device="${escapeHtml(device.device)}">${label}</button>
          </div>
        `;
      }).join("");
      return devices;
    }

    async function loadRun() {
      const res = await fetch("/api/run", { cache: "no-store" });
      const payload = await res.json();
      selected.run = payload.run || "";
      if (document.activeElement !== runInput) {
        runInput.value = selected.run;
      }
    }

    async function applyRun() {
      const run = runInput.value.trim();
      if (run === selected.run) return;
      applyRunButton.disabled = true;
      const res = await fetch("/api/run", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ run })
      });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.error || `HTTP ${res.status}`);
      }
      const payload = await res.json();
      selected.run = payload.run || "";
      runInput.value = selected.run;
      const devices = await loadDevices();
      await loadSections(devices);
      applyRunButton.disabled = false;
    }

    async function stopWebService() {
      if (!window.confirm("Stop web_service.service?")) return;
      const button = document.getElementById("stopService");
      button.disabled = true;
      setStatus("Stopping web service", false);
      const res = await fetch("/api/stop-service", { method: "POST" });
      if (!res.ok) {
        const payload = await res.json().catch(() => ({}));
        throw new Error(payload.error || `HTTP ${res.status}`);
      }
    }

    async function loadSections(devices) {
      const connected = (devices || []).filter(device => device.connected);
      if (!connected.length) {
        sectionsEl.innerHTML = '<div class="empty">No connected devices. Use Connect above to start logging.</div>';
        setStatus("No connected devices", false);
        return;
      }

      const payloads = await Promise.all(connected.map(async device => ({
        device,
        payload: await loadDeviceData(device.csv)
      })));

      const limit = payloads.find(item => item.payload.limit)?.payload.limit;
      if (limit) {
        selected.limit = String(limit);
        limitSelect.value = selected.limit;
      }

      sectionsEl.innerHTML = togetherHtml(payloads) + payloads.map(item => sectionHtml(item.device, item.payload)).join("");
      const togetherSection = sectionsEl.querySelector(".together-section");
      if (togetherSection) {
        drawTogetherChart(
          togetherSection.querySelector("canvas"),
          togetherSection.querySelector(".chart-range"),
          payloads.map((item, index) => ({
            name: item.device.device,
            color: seriesColors[index % seriesColors.length],
            points: pointsForRows(item.payload.rows || [])
          }))
        );
      }
      for (const section of sectionsEl.querySelectorAll(".monitor-section")) {
        const deviceName = section.dataset.device;
        const item = payloads.find(entry => entry.device.device === deviceName);
        if (!item) continue;
        drawIntrChart(
          section.querySelector("canvas"),
          section.querySelector(".chart-range"),
          item.payload.rows || []
        );
      }

      setStatus(`Live - ${connected.length} device${connected.length === 1 ? "" : "s"}`, true);
    }

    async function tick() {
      try {
        await loadRun();
        const devices = await loadDevices();
        await loadSections(devices);
      } catch (err) {
        setStatus(`Error: ${err.message}`, false);
      }
    }
    deviceListEl.addEventListener("click", event => {
      const button = event.target.closest("button[data-action]");
      if (!button) return;
      button.disabled = true;
      deviceAction(button.dataset.action, button.dataset.device)
        .catch(err => setStatus(`Error: ${err.message}`, false))
        .finally(() => { button.disabled = false; });
    });
    document.getElementById("refreshDevices").addEventListener("click", () => {
      loadDevices()
        .then(devices => loadSections(devices))
        .catch(err => setStatus(`Error: ${err.message}`, false));
    });
    limitSelect.addEventListener("change", () => {
      selected.limit = limitSelect.value;
      loadDevices()
        .then(devices => loadSections(devices))
        .catch(err => setStatus(`Error: ${err.message}`, false));
    });
    applyRunButton.addEventListener("click", () => {
      applyRun()
        .catch(err => setStatus(`Error: ${err.message}`, false))
        .finally(() => { applyRunButton.disabled = false; });
    });
    document.getElementById("stopService").addEventListener("click", () => {
      stopWebService().catch(err => {
        document.getElementById("stopService").disabled = false;
        setStatus(`Error: ${err.message}`, false);
      });
    });
    runInput.addEventListener("keydown", event => {
      if (event.key === "Enter") applyRunButton.click();
    });
    document.getElementById("refresh").addEventListener("click", tick);
    window.addEventListener("resize", () => {
      loadDevices().then(devices => loadSections(devices)).catch(() => {});
    });
    tick();
    setInterval(tick, 1000);
  </script>
</body>
</html>
"""


def csv_files(data_dir: Path) -> list[Path]:
    return sorted(data_dir.glob("cobo_rate*.csv"), key=lambda path: path.stat().st_mtime, reverse=True)


def safe_device_name(device: str) -> str:
    name = Path(device).name or device
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_")
    return name or "device"


def safe_run_name(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value):
        raise ValueError("run may contain only letters, numbers, dots, dashes, and underscores")
    return value


def output_file_for_device(device: str, run: str = "") -> str:
    device_name = safe_device_name(device)
    if run:
        return f"cobo_rate_{device_name}_{safe_run_name(run)}.csv"
    return f"cobo_rate_{device_name}.csv"


def discover_serial_devices() -> list[str]:
    return [str(path) for path in sorted(Path("/").glob("dev/ttyUSB*"))]


def validate_device(device: str) -> str:
    path = Path(device)
    if not path.is_absolute():
        path = Path("/dev") / device
    if not re.fullmatch(r"ttyUSB\d+", path.name):
        raise ValueError("device must be /dev/ttyUSB*")
    if path.parent != Path("/dev"):
        raise ValueError("device must be under /dev")
    return str(path)


def validate_present_device(device: str) -> str:
    device = validate_device(device)
    if not Path(device).exists():
        raise ValueError(f"{device} does not exist")
    return device


def cleanup_loggers() -> None:
    with LOGGER_LOCK:
        stopped = [device for device, process in LOGGER_PROCESSES.items() if process.poll() is not None]
        for device in stopped:
            LOGGER_PROCESSES.pop(device, None)


def list_device_status() -> list[dict[str, object]]:
    cleanup_loggers()
    discovered = discover_serial_devices()
    with LOGGER_LOCK:
        run = CURRENT_RUN
        known = sorted(set(discovered) | set(LOGGER_PROCESSES))
        return [
            {
                "device": device,
                "connected": device in LOGGER_PROCESSES and LOGGER_PROCESSES[device].poll() is None,
                "present": device in discovered,
                "csv": output_file_for_device(device, run),
            }
            for device in known
        ]


def start_logger(device: str) -> None:
    device = validate_present_device(device)
    cleanup_loggers()
    with LOGGER_LOCK:
        process = LOGGER_PROCESSES.get(device)
        if process is not None and process.poll() is None:
            return
        command = [
            sys.executable,
            str(ROOT_DIR / "cobo_rate_logger.py"),
            "--device",
            device,
            "--quiet",
        ]
        if CURRENT_RUN:
            command.extend(["--run", CURRENT_RUN])
        LOGGER_PROCESSES[device] = subprocess.Popen(command, cwd=ROOT_DIR)


def stop_logger(device: str) -> None:
    device = validate_device(device)
    with LOGGER_LOCK:
        process = LOGGER_PROCESSES.pop(device, None)
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def stop_all_loggers() -> None:
    with LOGGER_LOCK:
        devices = list(LOGGER_PROCESSES)
    for device in devices:
        try:
            stop_logger(device)
        except ValueError:
            pass


def stop_systemd_service_later() -> None:
    def stop_service() -> None:
        time.sleep(0.25)
        subprocess.run(["systemctl", "stop", "web_service.service"], check=False)

    threading.Thread(target=stop_service, daemon=True).start()


def connected_devices() -> list[str]:
    cleanup_loggers()
    with LOGGER_LOCK:
        return [device for device, process in LOGGER_PROCESSES.items() if process.poll() is None]


def apply_run(run: str) -> None:
    global CURRENT_RUN
    run = run.strip()
    if run:
        safe_run_name(run)
    if run == CURRENT_RUN:
        return

    devices = connected_devices()
    for device in devices:
        stop_logger(device)
    CURRENT_RUN = run
    for device in devices:
        try:
            start_logger(device)
        except ValueError as exc:
            print(f"Could not reconnect {device}: {exc}", file=sys.stderr, flush=True)


def clamp_limit(value: str | None, default: int) -> int:
    try:
        limit = int(value) if value else default
    except ValueError:
        limit = default
    return max(1, min(limit, MAX_ROWS))


def read_rows(path: Path, limit: int) -> list[dict[str, object]]:
    if not path.exists():
        return []

    with path.open(newline="", encoding="utf-8") as csv_file:
        rows = list(csv.DictReader(csv_file))

    selected = rows[-limit:]
    for row in selected:
        for key in ("mbps", "intr_per_s", "mem_occupied_pct"):
            row[key] = float(row[key]) if row.get(key) not in (None, "") else None
        for key in ("total_intr", "run_time_seconds"):
            row[key] = int(float(row[key])) if row.get(key) not in (None, "") else None
    return selected


class MonitorHandler(BaseHTTPRequestHandler):
    data_dir: Path = DEFAULT_DATA_DIR
    default_rows: int = DEFAULT_ROWS
    manage_devices: bool = False

    def log_message(self, fmt: str, *args: object) -> None:
        return

    def send_bytes(self, body: bytes, content_type: str, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        self.send_bytes(json.dumps(payload).encode("utf-8"), "application/json", status)

    def read_json_body(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        body = self.rfile.read(length)
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self.send_bytes(INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/files":
            files = [path.name for path in csv_files(self.data_dir)]
            self.send_json({"files": files})
            return
        if parsed.path == "/api/devices":
            self.send_json({"devices": list_device_status()})
            return
        if parsed.path == "/api/run":
            self.send_json({"run": CURRENT_RUN})
            return
        if parsed.path == "/api/data":
            query = parse_qs(parsed.query)
            requested = query.get("file", [""])[0]
            limit = clamp_limit(query.get("limit", [""])[0], self.default_rows)
            files = csv_files(self.data_dir)
            file_names = {path.name: path for path in files}

            if requested:
                path = file_names.get(Path(requested).name)
            else:
                path = files[0] if files else None

            if path is None:
                self.send_json({"file": None, "latest": None, "rows": [], "limit": limit})
                return

            rows = read_rows(path, limit)
            self.send_json({"file": path.name, "latest": rows[-1] if rows else None, "rows": rows, "limit": limit})
            return

        content_type = mimetypes.guess_type(parsed.path)[0] or "text/plain"
        self.send_bytes(b"Not found", content_type, HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in {"/api/connect", "/api/disconnect", "/api/run", "/api/stop-service"}:
            self.send_json({"error": "not found"}, HTTPStatus.NOT_FOUND)
            return
        if not self.manage_devices:
            self.send_json({"error": "device management is disabled"}, HTTPStatus.FORBIDDEN)
            return

        try:
            if parsed.path == "/api/stop-service":
                self.send_json({"ok": True, "message": "stopping web_service.service"})
                stop_systemd_service_later()
                return

            payload = self.read_json_body()
            if parsed.path == "/api/run":
                run = str(payload.get("run", "")).strip()
                apply_run(run)
                self.send_json({"ok": True, "run": CURRENT_RUN, "devices": list_device_status()})
                return

            device = str(payload.get("device", ""))
            if parsed.path == "/api/connect":
                start_logger(device)
                self.send_json({"ok": True, "devices": list_device_status()})
            else:
                stop_logger(device)
                self.send_json({"ok": True, "devices": list_device_status()})
        except (ValueError, json.JSONDecodeError) as exc:
            self.send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"bind host; default: {DEFAULT_HOST}")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"bind port; default: {DEFAULT_PORT}")
    parser.add_argument("--data-dir", default=str(DEFAULT_DATA_DIR), help="directory containing cobo_rate*.csv files")
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS, help=f"default recent rows to show; default: {DEFAULT_ROWS}")
    parser.add_argument("--manage-devices", action="store_true", help="allow web connect/disconnect of /dev/ttyUSB* loggers")
    parser.add_argument("--connect-device", action="append", default=[], help="connect a /dev/ttyUSB* logger at startup")
    args = parser.parse_args()

    MonitorHandler.data_dir = Path(args.data_dir).resolve()
    MonitorHandler.data_dir.mkdir(parents=True, exist_ok=True)
    MonitorHandler.default_rows = clamp_limit(str(args.rows), DEFAULT_ROWS)
    MonitorHandler.manage_devices = args.manage_devices
    for device in args.connect_device:
        try:
            start_logger(device)
        except ValueError as exc:
            print(f"Could not connect {device}: {exc}", file=sys.stderr, flush=True)

    server = ThreadingHTTPServer((args.host, args.port), MonitorHandler)
    print(f"CoBo web monitor: http://{args.host}:{args.port}")
    print(f"Reading CSV files from: {MonitorHandler.data_dir}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_all_loggers()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
