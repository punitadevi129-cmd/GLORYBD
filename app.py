import os
import sys
import json
import signal
import threading
import subprocess
import queue
import time
from datetime import datetime
from functools import wraps

from flask import (
    Flask, render_template_string, request, redirect,
    url_for, session, jsonify, Response, stream_with_context
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "kawsar-glory-secret-k3y-2024")

LOGIN_PASSWORD = os.environ.get("LOGIN_PASSWORD", "K")
ACCOUNTS_FILE  = os.path.join(os.path.dirname(__file__), "accounts.json")
CONFIG_FILE    = os.path.join(os.path.dirname(__file__), "config.json")
BOT_SCRIPT     = os.path.join(os.path.dirname(__file__), "bot.py")

DEFAULT_CLAN_ID = 3107067485

# ── Global bot process state ───────────────────────────────────────────────────
bot_process: subprocess.Popen | None = None
bot_lock    = threading.Lock()
log_queue   = queue.Queue(maxsize=2000)
bot_status  = {"running": False, "pid": None, "started_at": None}

ANSI_COLORS = {
    '\x1b[36m': '<span class="log-cyan">',
    '\x1b[32m': '<span class="log-green">',
    '\x1b[31m': '<span class="log-red">',
    '\x1b[33m': '<span class="log-yellow">',
    '\x1b[35m': '<span class="log-magenta">',
    '\x1b[0m':  '</span>',
    '\033[36m': '<span class="log-cyan">',
    '\033[32m': '<span class="log-green">',
    '\033[31m': '<span class="log-red">',
    '\033[33m': '<span class="log-yellow">',
    '\033[35m': '<span class="log-magenta">',
    '\033[0m':  '</span>',
}

def strip_ansi_to_html(text: str) -> str:
    for code, html in ANSI_COLORS.items():
        text = text.replace(code, html)
    # close any unclosed spans
    open_count  = text.count('<span')
    close_count = text.count('</span>')
    text += '</span>' * max(0, open_count - close_count)
    return text

def _pipe_reader(stream, label):
    """Read stdout/stderr from bot process and push into log_queue."""
    try:
        for raw_line in iter(stream.readline, ''):
            if not raw_line:
                break
            ts   = datetime.now().strftime("%H:%M:%S")
            html = strip_ansi_to_html(raw_line.rstrip())
            entry = f'<span class="log-ts">[{ts}]</span> {html}'
            try:
                log_queue.put_nowait(entry)
            except queue.Full:
                log_queue.get_nowait()
                log_queue.put_nowait(entry)
    except Exception:
        pass

def _start_bot():
    global bot_process, bot_status
    with bot_lock:
        if bot_process and bot_process.poll() is None:
            return False, "Already running"
        try:
            proc = subprocess.Popen(
                [sys.executable, "-u", BOT_SCRIPT],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
            )
            bot_process = proc
            bot_status["running"]    = True
            bot_status["pid"]        = proc.pid
            bot_status["started_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            ts = datetime.now().strftime("%H:%M:%S")
            log_queue.put_nowait(
                f'<span class="log-ts">[{ts}]</span> '
                f'<span class="log-green">▶ Bot process started — PID {proc.pid}</span>'
            )

            t = threading.Thread(target=_pipe_reader, args=(proc.stdout, "BOT"), daemon=True)
            t.start()

            # watcher thread
            def _watcher():
                proc.wait()
                with bot_lock:
                    bot_status["running"] = False
                    bot_status["pid"]     = None
                ts2 = datetime.now().strftime("%H:%M:%S")
                log_queue.put_nowait(
                    f'<span class="log-ts">[{ts2}]</span> '
                    f'<span class="log-red">■ Bot process exited (code {proc.returncode})</span>'
                )
            threading.Thread(target=_watcher, daemon=True).start()

            return True, f"Started PID {proc.pid}"
        except Exception as e:
            return False, str(e)

def _stop_bot():
    global bot_process, bot_status
    with bot_lock:
        if not bot_process or bot_process.poll() is not None:
            bot_status["running"] = False
            return False, "Not running"
        try:
            bot_process.terminate()
            try:
                bot_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                bot_process.kill()
            bot_status["running"] = False
            bot_status["pid"]     = None
            ts = datetime.now().strftime("%H:%M:%S")
            log_queue.put_nowait(
                f'<span class="log-ts">[{ts}]</span> '
                f'<span class="log-yellow">◼ Bot process stopped by user</span>'
            )
            return True, "Stopped"
        except Exception as e:
            return False, str(e)

# ── Auth decorator ─────────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logged_in"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

# ── Auto-start bot on Flask startup ───────────────────────────────────────────
def _auto_start():
    time.sleep(1.5)
    if not _accounts_file_exists():
        ts = datetime.now().strftime("%H:%M:%S")
        log_queue.put_nowait(
            f'<span class="log-ts">[{ts}]</span> '
            f'<span class="log-yellow">⚠ accounts.json not found — '
            f'go to the Accounts tab, paste your JSON, and click Save &amp; Start Bot.</span>'
        )
        return
    _start_bot()

threading.Thread(target=_auto_start, daemon=True).start()

# ══════════════════════════════════════════════════════════════════════════════
# HTML TEMPLATE
# ══════════════════════════════════════════════════════════════════════════════

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"/>
<title>KAWSARxGLORY ENGINE</title>
<style>
  :root {
    --bg:       #0a0a0f;
    --surface:  #111118;
    --card:     #16161f;
    --border:   #2a2a3a;
    --accent:   #00e5ff;
    --accent2:  #7c3aed;
    --green:    #00ff87;
    --red:      #ff4757;
    --yellow:   #ffd32a;
    --text:     #e8e8f0;
    --muted:    #6b6b8a;
    --radius:   22px;
    --radius-sm:14px;
    --shadow:   0 8px 32px rgba(0,0,0,.55);
    --glow:     0 0 24px rgba(0,229,255,.18);
  }

  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

  body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, 'SF Pro Display', 'Segoe UI', system-ui, sans-serif;
    min-height: 100vh;
    padding: env(safe-area-inset-top,0px) env(safe-area-inset-right,0px)
             env(safe-area-inset-bottom,0px) env(safe-area-inset-left,0px);
    -webkit-font-smoothing: antialiased;
  }

  /* ── LOGIN PAGE ───────────────────────────────────────────── */
  .login-wrap {
    display: flex; flex-direction: column; align-items: center;
    justify-content: center; min-height: 100vh; padding: 24px;
  }
  .login-logo {
    font-size: 15px; font-weight: 800; letter-spacing: .08em;
    color: var(--accent); text-transform: uppercase;
    margin-bottom: 8px;
  }
  .login-sub {
    font-size: 12px; color: var(--muted); margin-bottom: 40px;
    letter-spacing: .12em; text-transform: uppercase;
  }
  .login-card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius); padding: 32px 28px;
    width: 100%; max-width: 380px; box-shadow: var(--shadow), var(--glow);
  }
  .login-card h2 {
    font-size: 22px; font-weight: 700; margin-bottom: 28px;
    text-align: center; color: var(--text);
  }
  .field-label { font-size: 12px; color: var(--muted); margin-bottom: 8px; letter-spacing:.06em; text-transform:uppercase; }
  .field-input {
    width: 100%; background: var(--surface); border: 1.5px solid var(--border);
    border-radius: var(--radius-sm); color: var(--text);
    font-size: 18px; padding: 18px 20px; outline: none;
    transition: border-color .2s, box-shadow .2s;
  }
  .field-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(0,229,255,.12); }
  .field-wrap { margin-bottom: 20px; }
  .btn-login {
    width: 100%; padding: 20px; border: none; border-radius: var(--radius-sm);
    background: linear-gradient(135deg, var(--accent2), var(--accent));
    color: #fff; font-size: 17px; font-weight: 700; cursor: pointer;
    letter-spacing: .04em; transition: opacity .18s, transform .12s;
    margin-top: 8px;
  }
  .btn-login:active { opacity: .85; transform: scale(.98); }
  .login-err {
    background: rgba(255,71,87,.12); border: 1px solid var(--red);
    border-radius: var(--radius-sm); padding: 14px 18px; margin-bottom: 20px;
    color: var(--red); font-size: 14px; text-align: center;
  }

  /* ── MAIN APP ─────────────────────────────────────────────── */
  .header {
    background: var(--surface); border-bottom: 1px solid var(--border);
    padding: 16px 20px 0; position: sticky; top: 0; z-index: 100;
    backdrop-filter: blur(16px); -webkit-backdrop-filter: blur(16px);
  }
  .header-top {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 16px;
  }
  .header-logo { font-size: 13px; font-weight: 800; color: var(--accent); letter-spacing:.1em; }
  .header-logo span { color: var(--accent2); }
  .btn-logout {
    background: none; border: 1px solid var(--border); color: var(--muted);
    font-size: 13px; padding: 8px 16px; border-radius: 50px; cursor: pointer;
    transition: color .18s, border-color .18s;
  }
  .btn-logout:hover { color: var(--red); border-color: var(--red); }

  /* tabs */
  .tabs { display: flex; gap: 4px; }
  .tab-btn {
    flex: 1; padding: 13px 10px; background: none; border: none;
    color: var(--muted); font-size: 15px; font-weight: 600; cursor: pointer;
    border-bottom: 3px solid transparent; transition: color .18s, border-color .18s;
    letter-spacing: .02em;
  }
  .tab-btn.active { color: var(--accent); border-bottom-color: var(--accent); }

  .content { padding: 20px; max-width: 900px; margin: 0 auto; }

  /* ── STATUS CARD ──────────────────────────────────────────── */
  .status-card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius); padding: 22px 24px; margin-bottom: 20px;
    display: flex; align-items: center; gap: 20px; flex-wrap: wrap;
    box-shadow: var(--shadow);
  }
  .status-dot {
    width: 14px; height: 14px; border-radius: 50%; flex-shrink: 0;
    animation: pulse 2s infinite;
  }
  .status-dot.on  { background: var(--green); box-shadow: 0 0 10px var(--green); }
  .status-dot.off { background: var(--red); animation: none; box-shadow: 0 0 10px var(--red); }
  @keyframes pulse {
    0%,100% { opacity: 1; } 50% { opacity: .45; }
  }
  .status-info { flex: 1; min-width: 0; }
  .status-title { font-size: 16px; font-weight: 700; }
  .status-meta  { font-size: 13px; color: var(--muted); margin-top: 3px; }
  .btn-group { display: flex; gap: 10px; flex-shrink: 0; }
  .btn {
    padding: 13px 22px; border: none; border-radius: var(--radius-sm);
    font-size: 15px; font-weight: 700; cursor: pointer;
    transition: opacity .18s, transform .12s; letter-spacing:.02em;
  }
  .btn:active { opacity: .8; transform: scale(.97); }
  .btn-start   { background: var(--green); color: #000; }
  .btn-stop    { background: var(--red); color: #fff; }
  .btn-restart { background: var(--yellow); color: #000; }

  /* ── LOG BOX ──────────────────────────────────────────────── */
  .log-card {
    background: #0d0d12; border: 1px solid var(--border);
    border-radius: var(--radius); padding: 0; overflow: hidden;
    box-shadow: var(--shadow); margin-bottom: 20px;
  }
  .log-header {
    padding: 14px 20px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
    background: var(--card);
  }
  .log-header h3 { font-size: 14px; font-weight: 700; color: var(--muted); letter-spacing:.08em; text-transform:uppercase; }
  .btn-clear {
    background: none; border: 1px solid var(--border); color: var(--muted);
    font-size: 12px; padding: 6px 14px; border-radius: 50px; cursor: pointer;
    transition: color .18s, border-color .18s;
  }
  .btn-clear:hover { color: var(--accent); border-color: var(--accent); }
  #log-box {
    font-family: 'SF Mono', 'Fira Code', monospace;
    font-size: 13px; line-height: 1.65;
    padding: 18px 20px; height: 480px;
    overflow-y: auto; scroll-behavior: smooth;
    color: #c9d1d9;
  }
  #log-box .log-line { display: block; margin-bottom: 2px; word-break: break-all; }
  .log-ts      { color: #444460; }
  .log-green   { color: #00ff87; }
  .log-red     { color: #ff4757; }
  .log-yellow  { color: #ffd32a; }
  .log-cyan    { color: #00e5ff; }
  .log-magenta { color: #c084fc; }

  /* ── ACCOUNTS TAB ─────────────────────────────────────────── */
  .acct-card {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius); overflow: hidden; box-shadow: var(--shadow);
    margin-bottom: 20px;
  }
  .acct-header {
    padding: 16px 22px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px;
    background: var(--surface);
  }
  .acct-header h3 { font-size: 14px; font-weight: 700; color: var(--muted); letter-spacing:.08em; text-transform:uppercase; }
  .acct-actions { display: flex; gap: 8px; flex-wrap: wrap; }
  .btn-sm {
    padding: 10px 18px; border: none; border-radius: var(--radius-sm);
    font-size: 13px; font-weight: 700; cursor: pointer;
    transition: opacity .18s, transform .12s;
  }
  .btn-sm:active { opacity: .8; transform: scale(.97); }
  .btn-save    { background: var(--accent); color: #000; }
  .btn-import  { background: var(--accent2); color: #fff; }
  .btn-restart-sm { background: var(--yellow); color: #000; }
  .btn-add     { background: var(--green); color: #000; }

  #accounts-editor {
    width: 100%; background: #0d0d12; color: #c9d1d9;
    font-family: 'SF Mono', 'Fira Code', monospace;
    font-size: 13px; line-height: 1.6;
    padding: 20px; border: none; outline: none; resize: none;
    min-height: 420px; border-radius: 0;
  }

  /* accounts table */
  .acct-table { width: 100%; border-collapse: collapse; }
  .acct-table th, .acct-table td {
    padding: 14px 18px; text-align: left; font-size: 14px;
    border-bottom: 1px solid var(--border);
  }
  .acct-table th { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing:.08em; font-weight:700; }
  .acct-table td { color: var(--text); }
  .acct-table tr:last-child td { border-bottom: none; }
  .acct-table tr:hover td { background: rgba(255,255,255,.025); }
  .badge {
    display: inline-block; padding: 4px 10px; border-radius: 50px;
    font-size: 11px; font-weight: 700; letter-spacing:.06em;
  }
  .badge-green { background: rgba(0,255,135,.12); color: var(--green); }
  .badge-red   { background: rgba(255,71,87,.12);  color: var(--red); }

  /* edit modal-like area */
  .edit-json-wrap { padding: 0; }
  .edit-json-info {
    padding: 14px 22px; background: rgba(0,229,255,.05);
    border-bottom: 1px solid var(--border); font-size: 13px; color: var(--muted);
  }
  .btn-import-file {
    display: inline-block; cursor: pointer;
    color: var(--accent2); text-decoration: underline; font-size: 13px;
  }
  #file-import { display: none; }

  /* ── NO ACCOUNTS BANNER ───────────────────────────────────── */
  .no-accounts-banner {
    padding: 40px 24px; text-align: center;
    border-bottom: 1px solid var(--border);
    background: linear-gradient(180deg, rgba(124,58,237,.07) 0%, transparent 100%);
  }
  .no-accounts-icon  { font-size: 48px; margin-bottom: 14px; }
  .no-accounts-title {
    font-size: 20px; font-weight: 700; color: var(--text); margin-bottom: 10px;
  }
  .no-accounts-sub {
    font-size: 14px; color: var(--muted); line-height: 1.65; max-width: 440px; margin: 0 auto;
  }
  .no-accounts-sub strong { color: var(--accent); }

  #accounts-editor::placeholder { color: #3a3a55; }

  /* ── GUILD TAB ────────────────────────────────────────────── */
  .guild-hero-card {
    background: linear-gradient(135deg, rgba(124,58,237,.18) 0%, rgba(0,229,255,.08) 100%);
    border: 1px solid rgba(124,58,237,.35);
    border-radius: var(--radius); padding: 36px 24px;
    text-align: center; margin-bottom: 20px;
    box-shadow: var(--shadow), 0 0 40px rgba(124,58,237,.12);
  }
  .guild-hero-icon  { font-size: 52px; margin-bottom: 12px; }
  .guild-hero-label {
    font-size: 12px; color: var(--muted); text-transform: uppercase;
    letter-spacing: .12em; margin-bottom: 14px;
  }
  .guild-hero-id {
    font-size: 42px; font-weight: 800; letter-spacing: .04em;
    color: var(--accent); font-variant-numeric: tabular-nums;
    text-shadow: 0 0 32px rgba(0,229,255,.35);
    margin-bottom: 10px; word-break: break-all;
  }
  .guild-hero-sub { font-size: 12px; color: var(--muted); }
  .guild-hero-sub code {
    background: rgba(255,255,255,.06); padding: 2px 6px;
    border-radius: 4px; font-family: 'SF Mono','Fira Code',monospace;
    color: var(--accent2);
  }

  .guild-edit-wrap { padding: 0; }
  .guild-input-row { padding: 24px 22px; }
  .guild-input-group { max-width: 480px; }
  .guild-id-input {
    font-size: 22px !important; font-weight: 700 !important;
    letter-spacing: .04em; font-variant-numeric: tabular-nums;
    color: var(--accent) !important;
  }
  .guild-id-input::-webkit-inner-spin-button,
  .guild-id-input::-webkit-outer-spin-button { -webkit-appearance: none; margin: 0; }
  .guild-id-input[type=number] { -moz-appearance: textfield; }
  .guild-input-hint { font-size: 12px; color: var(--muted); margin-top: 8px; }

  .guild-history-wrap {
    padding: 0 22px 22px; border-top: 1px solid var(--border); padding-top: 16px;
    margin-top: 4px;
  }
  .guild-history-label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing:.08em; margin-bottom: 10px; }
  .guild-history-list { list-style: none; }
  .guild-history-list li {
    display: flex; align-items: center; gap: 10px;
    font-size: 13px; color: var(--muted); padding: 6px 0;
    border-bottom: 1px solid rgba(255,255,255,.04);
  }
  .guild-history-list li:last-child { border-bottom: none; }
  .guild-history-id   { color: var(--accent); font-weight: 700; font-variant-numeric: tabular-nums; }
  .guild-history-time { margin-left: auto; font-size: 11px; color: #3a3a55; }

  .guild-info-body { padding: 20px 22px; display: flex; flex-direction: column; gap: 18px; }
  .guild-info-row  { display: flex; align-items: flex-start; gap: 14px; font-size: 14px; color: var(--muted); line-height: 1.6; }
  .guild-info-icon { font-size: 22px; flex-shrink: 0; margin-top: 1px; }
  .guild-info-row strong { color: var(--text); }
  .guild-info-row code {
    background: rgba(255,255,255,.06); padding: 1px 6px;
    border-radius: 4px; font-family: 'SF Mono','Fira Code',monospace;
    font-size: 12px; color: var(--accent2);
  }

  /* import modal */
  .modal-bg {
    display: none; position: fixed; inset: 0;
    background: rgba(0,0,0,.7); z-index: 200;
    align-items: center; justify-content: center; padding: 20px;
  }
  .modal-bg.open { display: flex; }
  .modal {
    background: var(--card); border: 1px solid var(--border);
    border-radius: var(--radius); width: 100%; max-width: 540px;
    box-shadow: var(--shadow), var(--glow); overflow: hidden;
  }
  .modal-head {
    padding: 18px 22px; border-bottom: 1px solid var(--border);
    display: flex; align-items: center; justify-content: space-between;
  }
  .modal-head h3 { font-size: 16px; font-weight: 700; }
  .btn-close { background: none; border: none; color: var(--muted); font-size: 24px; cursor: pointer; }
  .modal-body { padding: 22px; }
  .modal-label { font-size: 12px; color: var(--muted); margin-bottom: 8px; letter-spacing:.06em; text-transform:uppercase; }
  #import-textarea {
    width: 100%; background: var(--surface); border: 1.5px solid var(--border);
    border-radius: var(--radius-sm); color: var(--text);
    font-family: 'SF Mono', 'Fira Code', monospace;
    font-size: 13px; padding: 14px 16px; outline: none;
    min-height: 200px; resize: vertical;
    transition: border-color .2s;
  }
  #import-textarea:focus { border-color: var(--accent); }
  .modal-footer { padding: 0 22px 22px; display: flex; gap: 10px; }
  .btn-modal-ok     { flex:1; padding: 16px; background: var(--accent); color: #000; border: none; border-radius: var(--radius-sm); font-size: 15px; font-weight: 700; cursor: pointer; }
  .btn-modal-cancel { flex:1; padding: 16px; background: var(--surface); color: var(--muted); border: 1px solid var(--border); border-radius: var(--radius-sm); font-size: 15px; font-weight: 700; cursor: pointer; }

  /* toast */
  #toast {
    position: fixed; bottom: 30px; left: 50%; transform: translateX(-50%);
    background: var(--surface); border: 1px solid var(--border);
    color: var(--text); padding: 14px 28px; border-radius: 50px;
    font-size: 14px; font-weight: 600; box-shadow: var(--shadow);
    z-index: 999; opacity: 0; transition: opacity .3s;
    pointer-events: none; white-space: nowrap;
  }
  #toast.show { opacity: 1; }

  .tab-pane { display: none; }
  .tab-pane.active { display: block; }

  /* scrollbar */
  ::-webkit-scrollbar { width: 6px; height: 6px; }
  ::-webkit-scrollbar-track { background: transparent; }
  ::-webkit-scrollbar-thumb { background: #2a2a3a; border-radius: 10px; }

  @media (max-width: 480px) {
    .header-logo { font-size: 11px; }
    .status-card { flex-direction: column; align-items: flex-start; }
    .btn-group { width: 100%; }
    .btn { flex: 1; text-align: center; padding: 14px 10px; }
    .acct-table th:nth-child(3), .acct-table td:nth-child(3),
    .acct-table th:nth-child(4), .acct-table td:nth-child(4) { display: none; }
  }
</style>
</head>
<body>

{% if not logged_in %}
<!-- ════ LOGIN PAGE ════ -->
<div class="login-wrap">
  <div class="login-logo">KAWSARx<span>GLORY</span></div>
  <div class="login-sub">ENGINE v2.0</div>
  <div class="login-card">
    <h2>🔐 Access Panel</h2>
    {% if error %}<div class="login-err">{{ error }}</div>{% endif %}
    <form method="post" action="/login">
      <div class="field-wrap">
        <div class="field-label">Password</div>
        <input class="field-input" type="password" name="password"
               placeholder="Enter password" autofocus autocomplete="current-password"/>
      </div>
      <button class="btn-login" type="submit">ENTER ENGINE</button>
    </form>
  </div>
</div>

{% else %}
<!-- ════ MAIN APP ════ -->
<div class="header">
  <div class="header-top">
    <div class="header-logo">KAWSARx<span>GLORY</span> ENGINE</div>
    <form method="post" action="/logout" style="margin:0">
      <button class="btn-logout" type="submit">Logout</button>
    </form>
  </div>
  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('logs', this)">📡 Logs</button>
    <button class="tab-btn"       onclick="switchTab('accounts', this)">👤 Accounts</button>
    <button class="tab-btn"       onclick="switchTab('guild', this)">🏰 Guild</button>
  </div>
</div>

<div class="content">

  <!-- STATUS CARD — always visible -->
  <div class="status-card">
    <div class="status-dot" id="status-dot"></div>
    <div class="status-info">
      <div class="status-title" id="status-title">Checking...</div>
      <div class="status-meta"  id="status-meta">—</div>
    </div>
    <div class="btn-group">
      <button class="btn btn-start"   onclick="botAction('start')">▶ Start</button>
      <button class="btn btn-stop"    onclick="botAction('stop')">■ Stop</button>
      <button class="btn btn-restart" onclick="botAction('restart')">↺ Restart</button>
    </div>
  </div>

  <!-- ── LOGS TAB ── -->
  <div class="tab-pane active" id="tab-logs">
    <div class="log-card">
      <div class="log-header">
        <h3>⚡ Live Output</h3>
        <button class="btn-clear" onclick="clearLogs()">Clear</button>
      </div>
      <div id="log-box"></div>
    </div>
  </div>

  <!-- ── ACCOUNTS TAB ── -->
  <div class="tab-pane" id="tab-accounts">
    <div class="acct-card">
      <div class="acct-header">
        <h3>👤 Accounts — accounts.json</h3>
        <div class="acct-actions">
          {% if not accounts_missing %}
          <button class="btn-sm btn-add"        onclick="addRow()">+ Add</button>
          <button class="btn-sm btn-import"     onclick="openModal()">📥 Import JSON</button>
          <button class="btn-sm btn-save"       onclick="saveAccounts()">💾 Save</button>
          <button class="btn-sm btn-restart-sm" onclick="saveAndRestart()">💾 Save &amp; Restart</button>
          {% else %}
          <button class="btn-sm btn-import"     onclick="openModal()">📥 Import JSON</button>
          <button class="btn-sm btn-restart-sm" onclick="saveAndStart()" style="background:var(--green);color:#000">💾 Save &amp; Start Bot</button>
          {% endif %}
        </div>
      </div>

      <!-- empty-state banner — only when file missing -->
      {% if accounts_missing %}
      <div class="no-accounts-banner">
        <div class="no-accounts-icon">📂</div>
        <div class="no-accounts-title">accounts.json not found</div>
        <div class="no-accounts-sub">
          Paste your accounts JSON in the editor below, then click
          <strong>Save &amp; Start Bot</strong>.<br/>
          Or use <strong>Import JSON</strong> to paste or upload a file.
        </div>
      </div>
      {% endif %}

      <!-- JSON editor -->
      <div class="edit-json-wrap">
        {% if not accounts_missing %}
        <div class="edit-json-info">
          Edit raw JSON below, or use Import to paste/upload a new accounts.json.
          Click <strong>Save</strong> to write to disk.
          Click <strong>Save &amp; Restart</strong> to apply and restart bot immediately.
        </div>
        {% endif %}
        <textarea id="accounts-editor" spellcheck="false"
          placeholder='Paste your accounts JSON here, e.g.:&#10;[&#10;  {&#10;    "uid": 123456789,&#10;    "password": "yourpass"&#10;  }&#10;]'>{{ accounts_json }}</textarea>
      </div>
    </div>

    <!-- parsed accounts preview table -->
    <div class="acct-card" id="acct-preview-card">
      <div class="acct-header"><h3>📋 Account Preview</h3></div>
      <div style="overflow-x:auto">
        <table class="acct-table" id="acct-table">
          <thead>
            <tr>
              <th>#</th>
              <th>UID</th>
              <th>Nickname</th>
              <th>Region</th>
              <th>Account ID</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="acct-tbody"></tbody>
        </table>
      </div>
    </div>
  </div>

  <!-- ── GUILD TAB ── -->
  <div class="tab-pane" id="tab-guild">

    <!-- Current value display card -->
    <div class="guild-hero-card">
      <div class="guild-hero-icon">🏰</div>
      <div class="guild-hero-label">Current Target Guild ID</div>
      <div class="guild-hero-id" id="guild-display-id">{{ target_clan_id }}</div>
      <div class="guild-hero-sub">From <code>config.json</code> → read by <code>bot.py</code> at startup</div>
    </div>

    <!-- Edit card -->
    <div class="acct-card">
      <div class="acct-header">
        <h3>✏️ Edit Guild ID</h3>
        <div class="acct-actions">
          <button class="btn-sm btn-save"       onclick="saveGuildId()">💾 Save</button>
          <button class="btn-sm btn-restart-sm" onclick="saveGuildAndRestart()">💾 Save &amp; Restart Bot</button>
        </div>
      </div>

      <div class="guild-edit-wrap">
        <div class="edit-json-info">
          Enter the new Guild / Clan ID below. The value is saved to <strong>config.json</strong>
          and picked up by <strong>bot.py</strong> on next start.<br/>
          Click <strong>Save &amp; Restart Bot</strong> to apply immediately.
        </div>

        <div class="guild-input-row">
          <div class="guild-input-group">
            <div class="field-label" style="margin-bottom:10px">Target Guild ID</div>
            <input
              id="guild-id-input"
              class="field-input guild-id-input"
              type="number"
              min="1"
              placeholder="e.g. 3107067485"
              value="{{ target_clan_id }}"
            />
            <div class="guild-input-hint">Numeric ID only — no spaces, no letters.</div>
          </div>
        </div>

        <!-- history list -->
        <div class="guild-history-wrap" id="guild-history-wrap" style="display:none">
          <div class="guild-history-label">Recent changes</div>
          <ul class="guild-history-list" id="guild-history-list"></ul>
        </div>
      </div>
    </div>

    <!-- Info card -->
    <div class="acct-card">
      <div class="acct-header"><h3>ℹ️ How it works</h3></div>
      <div class="guild-info-body">
        <div class="guild-info-row">
          <span class="guild-info-icon">📄</span>
          <div>
            <strong>config.json</strong> lives next to <code>bot.py</code>.
            It stores <code>target_clan_id</code> as a JSON number.
          </div>
        </div>
        <div class="guild-info-row">
          <span class="guild-info-icon">🤖</span>
          <div>
            <strong>bot.py</strong> reads <code>config.json</code> at startup.
            Changing the value here and restarting the bot applies it immediately.
          </div>
        </div>
        <div class="guild-info-row">
          <span class="guild-info-icon">🔁</span>
          <div>
            Use <strong>Save &amp; Restart Bot</strong> to write the new ID
            and restart <code>bot.py</code> in one click.
          </div>
        </div>
      </div>
    </div>

  </div><!-- /tab-guild -->

</div><!-- /content -->

<!-- ── IMPORT MODAL ── -->
<div class="modal-bg" id="import-modal">
  <div class="modal">
    <div class="modal-head">
      <h3>📥 Import accounts.json</h3>
      <button class="btn-close" onclick="closeModal()">×</button>
    </div>
    <div class="modal-body">
      <div class="modal-label">Paste JSON content below</div>
      <textarea id="import-textarea" placeholder='[{"uid": 123, "password": "...", ...}]'></textarea>
      <br/><br/>
      <div class="modal-label">— or —</div><br/>
      <label class="btn-import-file">
        📂 Upload accounts.json file
        <input type="file" id="file-import" accept=".json,application/json"/>
      </label>
    </div>
    <div class="modal-footer">
      <button class="btn-modal-cancel" onclick="closeModal()">Cancel</button>
      <button class="btn-modal-ok"     onclick="applyImport()">Apply Import</button>
    </div>
  </div>
</div>

<!-- TOAST -->
<div id="toast"></div>

{% endif %}

<script>
// ── TAB SWITCHING ────────────────────────────────────────────────
function switchTab(name, btn) {
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b  => b.classList.remove('active'));
  document.getElementById('tab-' + name).classList.add('active');
  btn.classList.add('active');
  if (name === 'accounts') renderPreviewTable();
}

// ── TOAST ────────────────────────────────────────────────────────
function toast(msg, color) {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.style.borderColor = color || '';
  t.style.color       = color || '';
  t.classList.add('show');
  setTimeout(() => t.classList.remove('show'), 2800);
}

// ── BOT STATUS POLL ──────────────────────────────────────────────
function updateStatus(data) {
  const dot   = document.getElementById('status-dot');
  const title = document.getElementById('status-title');
  const meta  = document.getElementById('status-meta');
  if (data.running) {
    dot.className   = 'status-dot on';
    title.textContent = '✅ Bot is RUNNING';
    meta.textContent  = `PID ${data.pid} · started ${data.started_at}`;
  } else {
    dot.className   = 'status-dot off';
    title.textContent = '⛔ Bot is STOPPED';
    meta.textContent  = 'Use Start button to run bot.py';
  }
}

function pollStatus() {
  fetch('/api/status').then(r => r.json()).then(updateStatus).catch(() => {});
}
setInterval(pollStatus, 3000);
pollStatus();

// ── BOT CONTROL ──────────────────────────────────────────────────
function botAction(action) {
  fetch('/api/bot/' + action, {method: 'POST'})
    .then(r => r.json())
    .then(d => {
      toast(d.message, d.ok ? '#00ff87' : '#ff4757');
      setTimeout(pollStatus, 800);
    })
    .catch(() => toast('Request failed', '#ff4757'));
}

// ── LOG STREAMING ────────────────────────────────────────────────
const logBox   = document.getElementById('log-box');
let   logLines = [];
let   autoScroll = true;
{% if logged_in %}
(function startSSE() {
  const ev = new EventSource('/api/logs/stream');
  ev.onmessage = function(e) {
    if (e.data === '__ping__') return;
    const line = document.createElement('span');
    line.className = 'log-line';
    line.innerHTML  = e.data;
    logBox.appendChild(line);
    logLines.push(line);
    if (logLines.length > 2000) {
      logBox.removeChild(logLines.shift());
    }
    if (autoScroll) logBox.scrollTop = logBox.scrollHeight;
  };
  ev.onerror = function() {
    setTimeout(startSSE, 3000);
  };
  logBox.addEventListener('scroll', function() {
    const atBottom = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 20;
    autoScroll = atBottom;
  });
})();
{% endif %}

function clearLogs() {
  logLines = [];
  logBox.innerHTML = '';
}

// ── ACCOUNTS EDITOR ──────────────────────────────────────────────
function getEditorJSON() {
  try {
    return JSON.parse(document.getElementById('accounts-editor').value);
  } catch(e) {
    toast('Invalid JSON: ' + e.message, '#ff4757');
    return null;
  }
}

function renderPreviewTable() {
  const data = getEditorJSON();
  if (!data || !Array.isArray(data)) return;
  const tbody = document.getElementById('acct-tbody');
  tbody.innerHTML = '';
  data.forEach(function(acc, i) {
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td>${i + 1}</td>
      <td><code style="color:var(--accent)">${acc.uid || '—'}</code></td>
      <td>${acc.nickname || acc.name || '—'}</td>
      <td><span class="badge badge-green">${acc.region || acc.selected_region || '—'}</span></td>
      <td style="color:var(--muted);font-size:12px">${acc.account_id || '—'}</td>
      <td><button onclick="removeRow(${i})" style="background:none;border:none;color:var(--red);font-size:18px;cursor:pointer">✕</button></td>
    `;
    tbody.appendChild(tr);
  });
}

function addRow() {
  const data = getEditorJSON();
  if (!data) return;
  data.push({uid: 0, password: "", nickname: "NEW_ACCOUNT", region: "BD", account_id: 0});
  document.getElementById('accounts-editor').value = JSON.stringify(data, null, 2);
  renderPreviewTable();
  toast('Row added — edit and save', '#00e5ff');
}

function removeRow(index) {
  const data = getEditorJSON();
  if (!data) return;
  data.splice(index, 1);
  document.getElementById('accounts-editor').value = JSON.stringify(data, null, 2);
  renderPreviewTable();
}

function saveAccounts(callback) {
  const data = getEditorJSON();
  if (!data) return;
  fetch('/api/accounts/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({accounts: data})
  }).then(r => r.json()).then(d => {
    toast(d.message, d.ok ? '#00ff87' : '#ff4757');
    if (d.ok && callback) callback();
  }).catch(() => toast('Save failed', '#ff4757'));
}

function saveAndRestart() {
  const data = getEditorJSON();
  if (!data) return;
  fetch('/api/accounts/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({accounts: data})
  }).then(r => r.json()).then(d => {
    if (!d.ok) { toast(d.message, '#ff4757'); return; }
    toast('Saved — restarting bot...', '#ffd32a');
    setTimeout(() => {
      fetch('/api/bot/restart', {method: 'POST'})
        .then(r => r.json())
        .then(d2 => { toast(d2.message, d2.ok ? '#00ff87' : '#ff4757'); pollStatus(); });
    }, 400);
  }).catch(() => toast('Failed', '#ff4757'));
}

// save JSON → then START bot (used when accounts.json didn't exist)
function saveAndStart() {
  const data = getEditorJSON();
  if (!data) return;
  if (!Array.isArray(data) || data.length === 0) {
    toast('Add at least one account before starting', '#ff4757'); return;
  }
  fetch('/api/accounts/save', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({accounts: data})
  }).then(r => r.json()).then(d => {
    if (!d.ok) { toast(d.message, '#ff4757'); return; }
    toast('accounts.json saved — starting bot...', '#ffd32a');
    setTimeout(() => {
      fetch('/api/bot/start', {method: 'POST'})
        .then(r => r.json())
        .then(d2 => {
          toast(d2.message, d2.ok ? '#00ff87' : '#ff4757');
          pollStatus();
          // reload page so banner disappears and normal buttons appear
          setTimeout(() => location.reload(), 1200);
        });
    }, 400);
  }).catch(() => toast('Failed', '#ff4757'));
}

// ── IMPORT MODAL ─────────────────────────────────────────────────
function openModal()  { document.getElementById('import-modal').classList.add('open'); }
function closeModal() { document.getElementById('import-modal').classList.remove('open'); }

document.getElementById('file-import') && document.getElementById('file-import').addEventListener('change', function(e) {
  const file = e.target.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = function(ev) {
    document.getElementById('import-textarea').value = ev.target.result;
  };
  reader.readAsText(file);
});

function applyImport() {
  const raw = document.getElementById('import-textarea').value.trim();
  if (!raw) { toast('Nothing to import', '#ff4757'); return; }
  try {
    const parsed = JSON.parse(raw);
    document.getElementById('accounts-editor').value = JSON.stringify(parsed, null, 2);
    renderPreviewTable();
    closeModal();
    toast('Imported — click Save or Save & Restart', '#00e5ff');
  } catch(e) {
    toast('Invalid JSON: ' + e.message, '#ff4757');
  }
}

// close modal on bg click
document.getElementById('import-modal') && document.getElementById('import-modal').addEventListener('click', function(e) {
  if (e.target === this) closeModal();
});

// ── GUILD TAB ────────────────────────────────────────────────────
let guildHistory = [];

function getGuildInputVal() {
  const raw = (document.getElementById('guild-id-input') || {}).value;
  if (!raw || !raw.trim()) { toast('Enter a Guild ID first', '#ff4757'); return null; }
  const n = parseInt(raw.trim(), 10);
  if (isNaN(n) || n <= 0) { toast('Guild ID must be a positive number', '#ff4757'); return null; }
  return n;
}

function _pushGuildHistory(id) {
  const ts = new Date().toLocaleTimeString();
  guildHistory.unshift({id, ts});
  if (guildHistory.length > 10) guildHistory.pop();
  const wrap = document.getElementById('guild-history-wrap');
  const list = document.getElementById('guild-history-list');
  if (!wrap || !list) return;
  wrap.style.display = 'block';
  list.innerHTML = guildHistory.map(h =>
    `<li><span>Changed to</span> <span class="guild-history-id">${h.id}</span><span class="guild-history-time">${h.ts}</span></li>`
  ).join('');
}

function _applyGuildSuccess(newId) {
  const disp = document.getElementById('guild-display-id');
  if (disp) disp.textContent = newId;
  _pushGuildHistory(newId);
}

function saveGuildId() {
  const id = getGuildInputVal();
  if (!id) return;
  fetch('/api/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({target_clan_id: id})
  }).then(r => r.json()).then(d => {
    toast(d.message, d.ok ? '#00ff87' : '#ff4757');
    if (d.ok) _applyGuildSuccess(id);
  }).catch(() => toast('Save failed', '#ff4757'));
}

function saveGuildAndRestart() {
  const id = getGuildInputVal();
  if (!id) return;
  fetch('/api/config', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({target_clan_id: id})
  }).then(r => r.json()).then(d => {
    if (!d.ok) { toast(d.message, '#ff4757'); return; }
    _applyGuildSuccess(id);
    toast('Guild ID saved — restarting bot...', '#ffd32a');
    setTimeout(() => {
      fetch('/api/bot/restart', {method: 'POST'})
        .then(r => r.json())
        .then(d2 => { toast(d2.message, d2.ok ? '#00ff87' : '#ff4757'); pollStatus(); });
    }, 400);
  }).catch(() => toast('Failed', '#ff4757'));
}
</script>
</body>
</html>
"""

# ══════════════════════════════════════════════════════════════════════════════
# ROUTES
# ══════════════════════════════════════════════════════════════════════════════

def _accounts_file_exists() -> bool:
    return os.path.isfile(ACCOUNTS_FILE)

# ── Config (config.json) helpers ───────────────────────────────────────────────
def _load_config() -> dict:
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"target_clan_id": DEFAULT_CLAN_ID}
    except Exception:
        return {"target_clan_id": DEFAULT_CLAN_ID}

def _save_config(cfg: dict) -> None:
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

def _get_clan_id() -> int:
    return int(_load_config().get("target_clan_id", DEFAULT_CLAN_ID))

def _load_accounts_json() -> str:
    try:
        with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return json.dumps(data, indent=2, ensure_ascii=False)
    except FileNotFoundError:
        return ""          # empty string = file does not exist
    except Exception as e:
        return f"// Error reading accounts.json: {e}\n[]"

@app.route("/")
@login_required
def index():
    accounts_json    = _load_accounts_json()
    accounts_missing = not _accounts_file_exists()
    target_clan_id   = _get_clan_id()
    return render_template_string(
        HTML,
        logged_in=True,
        error=None,
        accounts_json=accounts_json,
        accounts_missing=accounts_missing,
        target_clan_id=target_clan_id,
    )

@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("logged_in"):
        return redirect(url_for("index"))
    error = None
    if request.method == "POST":
        pw = request.form.get("password", "")
        if pw == LOGIN_PASSWORD:
            session["logged_in"] = True
            session.permanent    = True
            return redirect(url_for("index"))
        error = "Wrong password. Try again."
    return render_template_string(HTML, logged_in=False, error=error, accounts_json="[]")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))

# ── API ────────────────────────────────────────────────────────────────────────

@app.route("/api/status")
@login_required
def api_status():
    with bot_lock:
        if bot_process and bot_process.poll() is None:
            bot_status["running"] = True
            bot_status["pid"]     = bot_process.pid
        else:
            bot_status["running"] = False
            bot_status["pid"]     = None
    return jsonify(bot_status)

@app.route("/api/bot/<action>", methods=["POST"])
@login_required
def api_bot(action):
    if action == "start":
        ok, msg = _start_bot()
    elif action == "stop":
        ok, msg = _stop_bot()
    elif action == "restart":
        _stop_bot()
        time.sleep(1)
        ok, msg = _start_bot()
    else:
        return jsonify({"ok": False, "message": "Unknown action"}), 400
    return jsonify({"ok": ok, "message": msg})

@app.route("/api/logs/stream")
@login_required
def api_logs_stream():
    """SSE endpoint — streams log lines to browser."""
    def generate():
        # first flush the existing queue
        lines = []
        while not log_queue.empty():
            try:
                lines.append(log_queue.get_nowait())
            except queue.Empty:
                break
        for line in lines:
            yield f"data: {line}\n\n"

        # then stream new ones
        while True:
            try:
                line = log_queue.get(timeout=15)
                yield f"data: {line}\n\n"
            except queue.Empty:
                yield "data: __ping__\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control":    "no-cache",
            "X-Accel-Buffering":"no",
            "Connection":       "keep-alive",
        }
    )

@app.route("/api/accounts/save", methods=["POST"])
@login_required
def api_accounts_save():
    data = request.get_json(silent=True)
    if not data or "accounts" not in data:
        return jsonify({"ok": False, "message": "No accounts data provided"})
    accounts = data["accounts"]
    if not isinstance(accounts, list):
        return jsonify({"ok": False, "message": "accounts must be a JSON array"})
    try:
        with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
            json.dump(accounts, f, indent=2, ensure_ascii=False)
        return jsonify({"ok": True, "message": f"Saved {len(accounts)} account(s) to accounts.json"})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

@app.route("/api/config", methods=["GET"])
@login_required
def api_config_get():
    return jsonify(_load_config())

@app.route("/api/config", methods=["POST"])
@login_required
def api_config_post():
    data = request.get_json(silent=True)
    if not data or "target_clan_id" not in data:
        return jsonify({"ok": False, "message": "Missing target_clan_id"})
    raw = data["target_clan_id"]
    try:
        clan_id = int(str(raw).strip())
        if clan_id <= 0:
            raise ValueError("must be positive")
    except (ValueError, TypeError):
        return jsonify({"ok": False, "message": f"Invalid clan ID: {raw!r} — must be a positive integer"})
    cfg = _load_config()
    cfg["target_clan_id"] = clan_id
    try:
        _save_config(cfg)
        return jsonify({"ok": True, "message": f"Guild ID updated to {clan_id}", "target_clan_id": clan_id})
    except Exception as e:
        return jsonify({"ok": False, "message": str(e)})

# ══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False, threaded=True)
