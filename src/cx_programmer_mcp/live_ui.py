"""Zero-dependency floating Study Buddy Live HUD (HTTP + Server-Sent Events)."""

from __future__ import annotations

import argparse
import json
import queue
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from cx_programmer_mcp.study_buddy import StudyBuddySession

_HUD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<title>CP1E Study Buddy — Live HUD</title>
<style>
  :root {
    --bg-light: #f8fafc;
    --bg-dark: #0f172a;
    --card-light: #ffffff;
    --card-dark: #1e293b;
    --border-light: #cbd5e1;
    --border-dark: #334155;
    --text-light: #0f172a;
    --text-dark: #f1f5f9;
    --muted-light: #475569;
    --muted-dark: #94a3b8;
    --accent-light: #0284c7;
    --accent-dark: #38bdf8;
    --ok-light: #16a34a;
    --ok-dark: #4ade80;
    --warn-light: #d97706;
    --warn-dark: #fbbf24;
    --err-light: #dc2626;
    --err-dark: #f87171;
    --track-light: #e2e8f0;
    --track-dark: #0f172a;
    --thumb-light: #94a3b8;
    --thumb-dark: #475569;

    --bg: var(--bg-light);
    --card: var(--card-light);
    --border: var(--border-light);
    --text: var(--text-light);
    --muted: var(--muted-light);
    --accent: var(--accent-light);
    --ok: var(--ok-light);
    --warn: var(--warn-light);
    --err: var(--err-light);
    --sb-track: var(--track-light);
    --sb-thumb: var(--thumb-light);

    @media (prefers-color-scheme: dark) {
      --bg: var(--bg-dark);
      --card: var(--card-dark);
      --border: var(--border-dark);
      --text: var(--text-dark);
      --muted: var(--muted-dark);
      --accent: var(--accent-dark);
      --ok: var(--ok-dark);
      --warn: var(--warn-dark);
      --err: var(--err-dark);
      --sb-track: var(--track-dark);
      --sb-thumb: var(--thumb-dark);
    }

    @supports (color: light-dark(white, black)) {
      --bg: light-dark(var(--bg-light), var(--bg-dark));
      --card: light-dark(var(--card-light), var(--card-dark));
      --border: light-dark(var(--border-light), var(--border-dark));
      --text: light-dark(var(--text-light), var(--text-dark));
      --muted: light-dark(var(--muted-light), var(--muted-dark));
      --accent: light-dark(var(--accent-light), var(--accent-dark));
      --ok: light-dark(var(--ok-light), var(--ok-dark));
      --warn: light-dark(var(--warn-light), var(--warn-dark));
      --err: light-dark(var(--err-light), var(--err-dark));
      --sb-track: light-dark(var(--track-light), var(--track-dark));
      --sb-thumb: light-dark(var(--thumb-light), var(--thumb-dark));
    }

    color-scheme: light dark;
    accent-color: var(--accent);
    scrollbar-color: var(--sb-thumb) var(--sb-track);
  }

  * { box-sizing: border-box; }
  body {
    margin: 0;
    padding: 12px;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    font-size: 13px;
    line-height: 1.45;
  }

  .panel {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 12px;
    margin-bottom: 10px;
  }

  .top-row {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
  }

  .brand { font-weight: 700; font-size: 14px; }
  .pill {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11px;
    font-weight: 600;
    padding: 2px 8px;
    border-radius: 999px;
    border: 1px solid var(--border);
  }
  .pill.live { color: var(--ok); border-color: var(--ok); }
  .pill.err { color: var(--err); border-color: var(--err); }
  .pill.warn { color: var(--warn); border-color: var(--warn); }
  .pill.ok { color: var(--ok); border-color: var(--ok); }

  .muted { color: var(--muted); font-size: 12px; word-break: break-all; }

  .controls {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
    align-items: center;
    margin-top: 8px;
  }

  select, button {
    font: inherit;
    padding: 4px 8px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--bg);
    color: var(--text);
    cursor: pointer;
  }

  button.primary {
    border-color: var(--accent);
    color: var(--accent);
    font-weight: 600;
  }

  label.toggle {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 12px;
    cursor: pointer;
  }

  .stats {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 6px;
    margin-top: 8px;
  }

  .stat-box {
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px;
    text-align: center;
  }
  .stat-val { font-size: 16px; font-weight: 700; }
  .stat-lbl { font-size: 10px; color: var(--muted); text-transform: uppercase; }

  .badges { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .fixed-badge {
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    border: 1px solid var(--ok);
    color: var(--ok);
  }
  .diff-badge {
    font-size: 11px;
    padding: 2px 7px;
    border-radius: 6px;
    border: 1px solid var(--accent);
    color: var(--accent);
  }

  .rig-row {
    display: grid;
    grid-template-columns: 32px 1fr 56px;
    align-items: center;
    gap: 8px;
    margin: 6px 0;
  }

  .cyl-track {
    height: 14px;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 7px;
    overflow: hidden;
  }
  .cyl-fill {
    height: 100%;
    width: 0%;
    background: var(--accent);
    transition: width 0.08s linear;
  }
  .cyl-fill.c-cyl { background: #ea580c; }

  .lamps { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-top: 8px; }
  .led {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 11px;
    font-weight: 600;
  }
  .dot {
    width: 10px; height: 10px; border-radius: 50%;
    border: 1px solid var(--border);
    background: transparent;
  }
  .dot.on-green { background: #22c55e; border-color: #22c55e; }
  .dot.on-red { background: #ef4444; border-color: #ef4444; }

  .card {
    border: 1px solid var(--border);
    border-left: 4px solid var(--warn);
    border-radius: 8px;
    padding: 8px 10px;
    margin-top: 8px;
  }
  .card.error { border-left-color: var(--err); }
  .card.info { border-left-color: var(--accent); }
  .card-title { font-weight: 700; margin-bottom: 4px; }
  .nudge { font-style: italic; margin: 4px 0 6px; }

  details {
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 4px 8px;
    margin-top: 5px;
  }
  summary {
    list-style: none;
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }
  summary::before {
    content: "";
    inline-size: 0.7em;
    block-size: 0.7em;
    flex-shrink: 0;
    background-color: currentColor;
    clip-path: polygon(20% 10%, 85% 50%, 20% 90%);
    rotate: 0deg;
  }
  details[open] > summary::before {
    rotate: 90deg;
  }
  details::details-content {
    interpolate-size: allow-keywords;
    overflow: clip;
    contain: layout;
  }
  details:not([open])::details-content {
    block-size: 0;
  }
  @media (prefers-reduced-motion: no-preference) {
    summary::before { transition: rotate 0.2s; }
    details::details-content {
      transition: block-size, content-visibility, display;
      transition-duration: 0.25s;
      transition-behavior: allow-discrete;
    }
  }
  .hint-body { margin-top: 5px; font-size: 12px; color: var(--muted); }
  .scrub { width: 100%; margin-top: 6px; }
</style>
</head>
<body>
  <div class="panel">
    <div class="top-row">
      <div class="brand">CP1E Study Buddy HUD</div>
      <span id="connPill" class="pill live">SSE Connecting...</span>
    </div>
    <div id="fileInfo" class="muted" style="margin-top:4px;">Loading session...</div>
    <div class="controls">
      <select id="examSelect" aria-label="Exam Preset">
        <option value="freeform">Freeform (Zero Memory)</option>
        <option value="simple">Simple Mode (SET/RSET Minimal)</option>
        <option value="problem_x">Problem X (Boss Exam)</option>
        <option value="problem_m1">Problem M1 (W0.00-W0.07)</option>
        <option value="full_panel">Full 5-Cyl CP1E Panel</option>
        <option value="open">Open Mode (Safety Only)</option>
      </select>
      <label class="toggle">
        <input type="checkbox" id="clipToggle">
        Ctrl+C Clipboard Watch
      </label>
      <button id="recheckBtn" type="button" class="primary">Re-check</button>
    </div>
  </div>

  <div class="panel">
    <div class="top-row">
      <strong>Health &amp; Diff</strong>
      <span id="triggerBadge" class="pill">—</span>
    </div>
    <div class="stats">
      <div class="stat-box"><div id="statRungs" class="stat-val">0</div><div class="stat-lbl">Rungs</div></div>
      <div class="stat-box"><div id="statErr" class="stat-val">0</div><div class="stat-lbl">Errors</div></div>
      <div class="stat-box"><div id="statWarn" class="stat-val">0</div><div class="stat-lbl">Warnings</div></div>
      <div class="stat-box"><div id="statSim" class="stat-val">—</div><div class="stat-lbl">Sim</div></div>
    </div>
    <div id="diffBadges" class="badges"></div>
  </div>

  <div class="panel">
    <div class="top-row">
      <strong>Virtual CP1E Rig Playback</strong>
      <div style="display:flex; gap:6px; align-items:center;">
        <span id="simClock" class="muted">0.0s</span>
        <button id="playBtn" type="button">Play</button>
      </div>
    </div>
    <div id="rigBars"></div>
    <input id="simScrub" class="scrub" type="range" min="0" max="0" value="0" aria-label="Simulation timeline">
    <div class="lamps">
      <span class="led"><span id="ledLR" class="dot"></span>LR (<span id="lrAddr">101.03</span>)</span>
      <span class="led"><span id="ledLG" class="dot"></span>LG (<span id="lgAddr">101.02</span>)</span>
      <span id="tcReadout" class="muted"></span>
    </div>
  </div>

  <div class="panel">
    <div class="top-row">
      <strong>Socratic Coach</strong>
      <span id="cardCount" class="pill">0 items</span>
    </div>
    <div id="coachFeed"></div>
  </div>

<script>
(() => {
  let latestSnap = null;
  let frames = [];
  let frameIdx = 0;
  let playTimer = null;

  const el = (id) => document.getElementById(id);

  function postConfig(payload) {
    fetch("/api/config", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload)
    }).catch(() => {});
  }

  el("examSelect").addEventListener("change", (e) => postConfig({exam_preset: e.target.value}));
  el("clipToggle").addEventListener("change", (e) => postConfig({watch_clipboard: e.target.checked}));
  el("recheckBtn").addEventListener("click", () => postConfig({recheck: true}));

  function renderFrame(idx) {
    if (!frames.length) return;
    frameIdx = Math.max(0, Math.min(frames.length - 1, idx));
    el("simScrub").value = String(frameIdx);
    const f = frames[frameIdx];
    el("simClock").textContent = (f.time_s ?? 0).toFixed(1) + "s";

    const bars = el("rigBars");
    bars.textContent = "";
    const cyls = f.cylinders || {};
    const reeds = f.reeds || {};
    Object.keys(cyls).forEach((name) => {
      const row = document.createElement("div");
      row.className = "rig-row";

      const lbl = document.createElement("strong");
      lbl.textContent = name;

      const track = document.createElement("div");
      track.className = "cyl-track";
      const fill = document.createElement("div");
      fill.className = "cyl-fill" + (name === "C" ? " c-cyl" : "");
      fill.style.width = Math.round((cyls[name] || 0) * 100) + "%";
      track.appendChild(fill);

      const st = document.createElement("span");
      st.className = "muted";
      const r = reeds[name] || {};
      st.textContent = r.ext ? (name + "+") : (r.ret ? (name + "-") : "~");

      row.append(lbl, track, st);
      bars.appendChild(row);
    });

    el("ledLR").className = "dot" + (f.lamps && f.lamps.LR ? " on-red" : "");
    el("ledLG").className = "dot" + (f.lamps && f.lamps.LG ? " on-green" : "");

    const tcParts = [];
    Object.entries(f.timers || {}).forEach(([k, v]) => tcParts.push(k + ":" + v.acc_s + "s"));
    Object.entries(f.counters || {}).forEach(([k, v]) => tcParts.push(k + "=" + v.pv));
    el("tcReadout").textContent = tcParts.join(" | ");
  }

  function stopPlay() {
    if (playTimer) {
      clearInterval(playTimer);
      playTimer = null;
      el("playBtn").textContent = "Play";
    }
  }

  el("playBtn").addEventListener("click", () => {
    if (playTimer) { stopPlay(); return; }
    if (!frames.length) return;
    if (frameIdx >= frames.length - 1) frameIdx = 0;
    el("playBtn").textContent = "Pause";
    playTimer = setInterval(() => {
      if (frameIdx >= frames.length - 1) { stopPlay(); return; }
      renderFrame(frameIdx + 1);
    }, 90);
  });

  el("simScrub").addEventListener("input", (e) => {
    stopPlay();
    renderFrame(Number(e.target.value));
  });

  function renderSnapshot(snap) {
    latestSnap = snap;
    el("fileInfo").textContent = (snap.file_path || "") + " (saves: " + (snap.save_count ?? 0) + ")";
    el("examSelect").value = snap.exam_preset || "freeform";
    el("clipToggle").checked = Boolean(snap.watch_clipboard);
    el("triggerBadge").textContent = snap.trigger_source || "ready";

    const ioMap = snap.io_map || {};
    el("lrAddr").textContent = ioMap.LAMP2 || "101.03";
    el("lgAddr").textContent = ioMap.LAMP1 || "101.02";

    const s = snap.summary || {};
    el("statRungs").textContent = String(s.rung_count ?? 0);
    el("statErr").textContent = String(s.error_count ?? 0);
    el("statWarn").textContent = String(s.warning_count ?? 0);
    el("statSim").textContent = s.sim_passed ? "PASS" : "CHECK";
    el("statSim").style.color = s.sim_passed ? "var(--ok)" : "var(--warn)";

    const badges = el("diffBadges");
    badges.textContent = "";
    const smp = snap.simplicity || {};
    if (smp.logic_rung_count > 0) {
      const sb = document.createElement("span");
      sb.className = "diff-badge";
      sb.textContent = "Contacts: " + (smp.total_contacts ?? 0) + " (max " + (smp.max_contacts_per_rung ?? 0) + "/rung)";
      badges.appendChild(sb);
    }
    const diff = snap.diff || {};
    (diff.fixed_issues || []).forEach((title) => {
      const b = document.createElement("span");
      b.className = "fixed-badge";
      b.textContent = "Fixed: " + title;
      badges.appendChild(b);
    });
    (diff.modified_rungs || []).forEach((r) => {
      const b = document.createElement("span");
      b.className = "diff-badge";
      b.textContent = "Edited Rung " + r.rung_index;
      badges.appendChild(b);
    });
    (diff.added_rungs || []).forEach((r) => {
      const b = document.createElement("span");
      b.className = "diff-badge";
      b.textContent = "Added Rung " + r.rung_index;
      badges.appendChild(b);
    });

    frames = (snap.simulation && snap.simulation.keyframes) ? snap.simulation.keyframes : [];
    el("simScrub").max = String(Math.max(0, frames.length - 1));
    stopPlay();
    renderFrame(Math.max(0, frames.length - 1));

    const cards = snap.coaching_cards || [];
    el("cardCount").textContent = cards.length + " item" + (cards.length === 1 ? "" : "s");
    const feed = el("coachFeed");
    feed.textContent = "";

    if (!cards.length) {
      const clean = document.createElement("div");
      clean.className = "pill ok";
      clean.style.marginTop = "8px";
      clean.textContent = "All static, CP1E rule, and simulation checks look clean!";
      feed.appendChild(clean);
      return;
    }

    cards.forEach((c) => {
      const card = document.createElement("div");
      card.className = "card " + (c.severity || "warning");

      const title = document.createElement("div");
      title.className = "card-title";
      title.textContent = (c.severity || "").toUpperCase() + " — " + (c.title || c.code);

      const obs = document.createElement("div");
      obs.className = "muted";
      obs.textContent = c.observation || "";

      const nudge = document.createElement("div");
      nudge.className = "nudge";
      nudge.textContent = c.socratic_nudge || "";

      card.append(title, obs, nudge);

      const hints = c.hints || {};
      [
        ["tier_1", "Hint 1 — Concept"],
        ["tier_2", "Hint 2 — Signal Focus"],
        ["tier_3", "Hint 3 — Pattern"]
      ].forEach(([key, label]) => {
        if (!hints[key]) return;
        const det = document.createElement("details");
        const sum = document.createElement("summary");
        sum.textContent = label;
        const body = document.createElement("div");
        body.className = "hint-body";
        body.textContent = hints[key];
        det.append(sum, body);
        card.appendChild(det);
      });

      feed.appendChild(card);
    });
  }

  fetch("/api/status").then((r) => r.json()).then(renderSnapshot).catch(() => {});

  const evtSource = new EventSource("/events");
  evtSource.onopen = () => {
    el("connPill").className = "pill live";
    el("connPill").textContent = "LIVE (Ctrl+S)";
  };
  evtSource.onmessage = (e) => {
    try { renderSnapshot(JSON.parse(e.data)); } catch (_) {}
  };
  evtSource.onerror = () => {
    el("connPill").className = "pill warn";
    el("connPill").textContent = "Reconnecting...";
  };
})();
</script>
</body>
</html>
"""


class LiveHudServer:
    """Thread-safe local HTTP + SSE Study Buddy HUD server (zero stdout/stderr logging)."""

    def __init__(self, session: StudyBuddySession, host: str = "127.0.0.1", port: int = 0) -> None:
        self.session = session
        self.host = host
        self._clients: list[queue.Queue[str]] = []
        self._clients_lock = threading.Lock()
        self._stop_event = threading.Event()
        self._sub_cb = self._on_session_update

        hud_ref = self

        class _HudHandler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                # Silence HTTP logging completely to preserve clean MCP stdio JSON-RPC transport.
                return

            def _send_json(self, data: Any, status: HTTPStatus = HTTPStatus.OK) -> None:
                body = json.dumps(data, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path == "/" or path == "/index.html":
                    body = _HUD_HTML.encode("utf-8")
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return

                if path == "/api/status":
                    self._send_json(hud_ref.session.get_snapshot(include_all_hints_for_hud=True))
                    return

                if path == "/events":
                    self.send_response(HTTPStatus.OK)
                    self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.end_headers()

                    q: queue.Queue[str] = queue.Queue(maxsize=20)
                    with hud_ref._clients_lock:
                        hud_ref._clients.append(q)

                    try:
                        initial = json.dumps(
                            hud_ref.session.get_snapshot(include_all_hints_for_hud=True),
                            ensure_ascii=False,
                        )
                        self.wfile.write(f"data: {initial}\n\n".encode("utf-8"))
                        self.wfile.flush()

                        while not hud_ref._stop_event.is_set():
                            try:
                                msg = q.get(timeout=0.5)
                                self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                                self.wfile.flush()
                            except queue.Empty:
                                continue
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        pass
                    finally:
                        with hud_ref._clients_lock:
                            if q in hud_ref._clients:
                                hud_ref._clients.remove(q)
                    return

                self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path != "/api/config":
                    self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
                    return

                length = int(self.headers.get("Content-Length", "0") or 0)
                raw = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
                try:
                    payload = json.loads(raw.decode("utf-8") or "{}")
                    snap = hud_ref.session.update_config(
                        exam_preset=payload.get("exam_preset"),
                        watch_clipboard=payload.get("watch_clipboard"),
                        trigger_recheck=bool(payload.get("recheck", False)),
                    )
                    self._send_json(snap)
                except Exception as exc:
                    self._send_json({"error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

        class _QuietThreadingHTTPServer(ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._httpd = _QuietThreadingHTTPServer((host, port), _HudHandler)
        self.port = int(self._httpd.server_address[1])
        self.url = f"http://{self.host}:{self.port}/"
        self._server_thread: threading.Thread | None = None

    def _on_session_update(self, snapshot: dict[str, Any]) -> None:
        encoded = json.dumps(snapshot, ensure_ascii=False)
        with self._clients_lock:
            for q in self._clients:
                try:
                    if q.full():
                        q.get_nowait()
                    q.put_nowait(encoded)
                except Exception:
                    pass

    def start(self) -> str:
        """Start serving HUD HTTP/SSE in a daemon thread and return its URL."""
        self._stop_event.clear()
        self.session.subscribe(self._sub_cb)
        self._server_thread = threading.Thread(
            target=self._httpd.serve_forever,
            kwargs={"poll_interval": 0.25},
            name="cxp-study-hud",
            daemon=True,
        )
        self._server_thread.start()
        return self.url

    def stop(self) -> None:
        """Stop HTTP/SSE server cleanly."""
        self._stop_event.set()
        self.session.unsubscribe(self._sub_cb)
        try:
            self._httpd.shutdown()
            self._httpd.server_close()
        except Exception:
            pass
        if self._server_thread and self._server_thread.is_alive():
            self._server_thread.join(timeout=1.5)


def cli_main(argv: list[str] | None = None) -> None:
    """Standalone CLI launcher for the CP1E Study Buddy Live HUD."""
    parser = argparse.ArgumentParser(description="Omron CP1E Real-Time Study Buddy HUD")
    parser.add_argument("file_path", help="Path to .cxp or .cxt project file to watch")
    parser.add_argument("--exam", default="freeform", help="Exam preset: freeform, simple, problem_x, problem_m1, full_panel, open")
    parser.add_argument("--rig", default=None, help="Optional rig preset override: cp1e_ab_da_c_sa, cp1e_abc_da, cp1e_full_panel")
    parser.add_argument("--io-map", dest="io_map", default=None, help="Optional custom I/O map JSON file path or inline JSON string")
    parser.add_argument("--clipboard", action="store_true", help="Also watch Ctrl+C mnemonic copies")
    parser.add_argument("--port", type=int, default=8765, help="Local HTTP port (default: 8765)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser window")
    args = parser.parse_args(argv)

    session = StudyBuddySession(
        file_path=args.file_path,
        exam_preset=args.exam,
        watch_clipboard=args.clipboard,
        rig_preset=args.rig,
        io_map=args.io_map,
    )
    session.start()
    hud = LiveHudServer(session, port=args.port)
    url = hud.start()
    sys.stderr.write(f"CP1E Study Buddy HUD listening at {url} (watching {session.file_path})\n")
    sys.stderr.flush()

    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    try:
        while True:
            threading.Event().wait(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        hud.stop()
        session.stop()
