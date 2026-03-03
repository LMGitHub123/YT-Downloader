#!/usr/bin/env python3
"""
Local Video Downloader — Flask Web UI
Run: python app.py  →  open http://localhost:5000
"""

import os
import threading
import uuid
from pathlib import Path

import yt_dlp
from flask import Flask, jsonify, render_template_string, request, send_from_directory

# ── Config ────────────────────────────────────────────────────────────────────
DOWNLOAD_DIR = Path.home() / "Documents" / "Downloader Project" / "downloads"

app = Flask(__name__)

# job_id → { status, percent, speed, eta, filename, error }s
jobs: dict[str, dict] = {}

# Browser to pull cookies from (helps with TikTok/Instagram auth)
# Options: "chrome", "firefox", "edge", "safari", or None to disable
COOKIE_BROWSER = None

PRESETS = {
    "best_video": {
        "label": "Best Quality (MP4)",
        "icon": "🎬",
        "opts": {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
        },
    },
    "mp3": {
        "label": "Audio Only (MP3)",
        "icon": "🎵",
        "opts": {
            "format": "bestaudio/best",
            "postprocessors": [{
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "192",
            }],
        },
    },
    "720p": {
        "label": "720p (MP4)",
        "icon": "📺",
        "opts": {
            "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best[height<=720]",
            "merge_output_format": "mp4",
        },
    },
    "480p": {
        "label": "480p (MP4)",
        "icon": "📱",
        "opts": {
            "format": "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/best[height<=480][ext=mp4]/best[height<=480]",
            "merge_output_format": "mp4",
        },
    },
}

# ── HTML Template ─────────────────────────────────────────────────────────────
HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Video Downloader</title>
<style>
  :root {
    --bg: #0f0f13;
    --card: #1a1a24;
    --border: #2a2a3a;
    --accent: #7c6aff;
    --accent2: #ff6a9b;
    --text: #e8e8f0;
    --muted: #6b6b80;
    --success: #4ade80;
    --error: #f87171;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }
  .container { width: 100%; max-width: 560px; }

  h1 {
    font-size: 1.6rem;
    font-weight: 700;
    text-align: center;
    margin-bottom: 6px;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
  }
  .subtitle {
    text-align: center;
    color: var(--muted);
    font-size: 0.85rem;
    margin-bottom: 28px;
  }

  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 24px;
    margin-bottom: 16px;
  }

  label { display: block; font-size: 0.8rem; color: var(--muted); margin-bottom: 6px; font-weight: 600; letter-spacing: .04em; text-transform: uppercase; }

  input[type="text"] {
    width: 100%;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    color: var(--text);
    font-size: 0.95rem;
    padding: 12px 14px;
    outline: none;
    transition: border-color .2s;
  }
  input[type="text"]:focus { border-color: var(--accent); }
  input[type="text"]::placeholder { color: var(--muted); }

  .presets {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
    margin-top: 16px;
  }
  .preset-btn {
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 10px;
    color: var(--text);
    cursor: pointer;
    font-size: 0.85rem;
    padding: 10px 12px;
    text-align: left;
    transition: border-color .2s, background .2s;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .preset-btn:hover { border-color: var(--accent); }
  .preset-btn.active { border-color: var(--accent); background: #2a2040; }
  .preset-btn .icon { font-size: 1.1rem; }

  .btn {
    width: 100%;
    background: linear-gradient(135deg, var(--accent), var(--accent2));
    border: none;
    border-radius: 10px;
    color: #fff;
    cursor: pointer;
    font-size: 1rem;
    font-weight: 600;
    padding: 13px;
    margin-top: 18px;
    transition: opacity .2s, transform .1s;
  }
  .btn:hover { opacity: .9; }
  .btn:active { transform: scale(.99); }
  .btn:disabled { opacity: .45; cursor: not-allowed; }

  /* Progress */
  #progress-card { display: none; }
  .meta { display: flex; gap: 10px; margin-bottom: 14px; align-items: flex-start; }
  .meta img { width: 72px; height: 50px; object-fit: cover; border-radius: 6px; background: var(--border); flex-shrink: 0; }
  .meta-text .title { font-size: 0.9rem; font-weight: 600; line-height: 1.3; }
  .meta-text .uploader { font-size: 0.78rem; color: var(--muted); margin-top: 3px; }

  .bar-wrap { background: var(--border); border-radius: 99px; height: 8px; overflow: hidden; }
  .bar { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent2)); border-radius: 99px; width: 0%; transition: width .3s; }

  .stats { display: flex; justify-content: space-between; font-size: 0.78rem; color: var(--muted); margin-top: 6px; }
  .status-msg { font-size: 0.85rem; margin-top: 12px; min-height: 1.2em; }
  .status-msg.success { color: var(--success); }
  .status-msg.error { color: var(--error); }

  .dl-btn {
    display: none;
    width: 100%;
    background: #1e3a2a;
    border: 1px solid var(--success);
    border-radius: 10px;
    color: var(--success);
    cursor: pointer;
    font-size: 0.9rem;
    font-weight: 600;
    padding: 11px;
    margin-top: 12px;
    text-decoration: none;
    text-align: center;
    transition: background .2s;
  }
  .dl-btn:hover { background: #25472f; }
</style>
</head>
<body>
<div class="container">
  <h1>⬇ Video Downloader</h1>
  <p class="subtitle">YouTube · TikTok · Instagram · Twitter · and 1000+ more</p>

  <div class="card">
    <label>URL</label>
    <input type="text" id="url" placeholder="https://www.youtube.com/watch?v=..." />

    <div style="margin-top:18px;">
      <label>Format</label>
      <div class="presets" id="presets">
        <button class="preset-btn active" data-key="best_video"><span class="icon">🎬</span>Best Quality (MP4)</button>
        <button class="preset-btn" data-key="mp3"><span class="icon">🎵</span>Audio Only (MP3)</button>
        <button class="preset-btn" data-key="720p"><span class="icon">📺</span>720p (MP4)</button>
        <button class="preset-btn" data-key="480p"><span class="icon">📱</span>480p (MP4)</button>
      </div>
    </div>

    <button class="btn" id="dl-btn" onclick="startDownload()">Download</button>
  </div>

  <div class="card" id="progress-card">
    <div class="meta" id="meta" style="display:none">
      <img id="thumb" src="" alt="">
      <div class="meta-text">
        <div class="title" id="meta-title"></div>
        <div class="uploader" id="meta-uploader"></div>
      </div>
    </div>
    <div class="bar-wrap"><div class="bar" id="bar"></div></div>
    <div class="stats">
      <span id="pct">0%</span>
      <span id="speed"></span>
      <span id="eta"></span>
    </div>
    <div class="status-msg" id="status-msg"></div>
    <a class="dl-btn" id="save-btn" href="#" download>💾 Save File</a>
  </div>
</div>

<script>
  let selectedPreset = 'best_video';
  let pollTimer = null;

  document.querySelectorAll('.preset-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.preset-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      selectedPreset = btn.dataset.key;
    });
  });

  async function startDownload() {
    const url = document.getElementById('url').value.trim();
    if (!url) { alert('Please enter a URL.'); return; }

    const dlBtn = document.getElementById('dl-btn');
    dlBtn.disabled = true;
    dlBtn.textContent = 'Fetching info...';

    document.getElementById('progress-card').style.display = 'block';
    document.getElementById('save-btn').style.display = 'none';
    document.getElementById('meta').style.display = 'none';
    setStatus('', '');
    setBar(0, '', '');

    try {
      const res = await fetch('/download', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ url, preset: selectedPreset })
      });
      const data = await res.json();
      if (data.error) { setStatus(data.error, 'error'); dlBtn.disabled = false; dlBtn.textContent = 'Download'; return; }

      // Show meta
      if (data.title) {
        document.getElementById('meta-title').textContent = data.title;
        document.getElementById('meta-uploader').textContent = data.uploader || '';
        if (data.thumbnail) document.getElementById('thumb').src = data.thumbnail;
        document.getElementById('meta').style.display = 'flex';
      }

      dlBtn.textContent = 'Downloading...';
      poll(data.job_id);
    } catch (e) {
      setStatus('Request failed: ' + e, 'error');
      dlBtn.disabled = false;
      dlBtn.textContent = 'Download';
    }
  }

  function poll(jobId) {
    clearTimeout(pollTimer);
    pollTimer = setTimeout(async () => {
      const res = await fetch('/status/' + jobId);
      const job = await res.json();

      if (job.status === 'downloading') {
        setBar(parseFloat(job.percent) || 0, job.speed, job.eta);
        setStatus('Downloading...', '');
        poll(jobId);
      } else if (job.status === 'processing') {
        setBar(100, '', '');
        setStatus('Post-processing...', '');
        poll(jobId);
      } else if (job.status === 'done') {
        setBar(100, '', '');
        setStatus('✓ Complete!', 'success');
        const saveBtn = document.getElementById('save-btn');
        saveBtn.href = '/file/' + encodeURIComponent(job.filename);
        saveBtn.download = job.filename;
        saveBtn.style.display = 'block';
        const dlBtn = document.getElementById('dl-btn');
        dlBtn.disabled = false;
        dlBtn.textContent = 'Download';
      } else if (job.status === 'error') {
        setStatus('Error: ' + job.error, 'error');
        const dlBtn = document.getElementById('dl-btn');
        dlBtn.disabled = false;
        dlBtn.textContent = 'Download';
      } else {
        poll(jobId);
      }
    }, 600);
  }

  function setBar(pct, speed, eta) {
    document.getElementById('bar').style.width = pct + '%';
    document.getElementById('pct').textContent = pct ? pct.toFixed(1) + '%' : '0%';
    document.getElementById('speed').textContent = speed || '';
    document.getElementById('eta').textContent = eta ? 'ETA ' + eta : '';
  }

  function setStatus(msg, cls) {
    const el = document.getElementById('status-msg');
    el.textContent = msg;
    el.className = 'status-msg ' + cls;
  }
</script>
</body>
</html>"""

# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template_string(HTML)


@app.route("/download", methods=["POST"])
def start_download():
    data = request.json
    url = (data.get("url") or "").strip()
    preset_key = data.get("preset", "best_video")

    if not url:
        return jsonify({"error": "No URL provided."})
    if preset_key not in PRESETS:
        return jsonify({"error": "Invalid preset."})

    # Fetch info first
    try:
        with yt_dlp.YoutubeDL({"quiet": True}) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as e:
        return jsonify({"error": str(e)})

    job_id = str(uuid.uuid4())
    jobs[job_id] = {"status": "starting", "percent": 0, "speed": "", "eta": "", "filename": "", "error": ""}

    thread = threading.Thread(target=run_download, args=(job_id, url, preset_key), daemon=True)
    thread.start()

    return jsonify({
        "job_id": job_id,
        "title": info.get("title", ""),
        "uploader": info.get("uploader", ""),
        "thumbnail": info.get("thumbnail", ""),
    })


@app.route("/status/<job_id>")
def job_status(job_id):
    job = jobs.get(job_id, {"status": "error", "error": "Job not found."})
    return jsonify(job)


@app.route("/file/<filename>")
def serve_file(filename):
    return send_from_directory(DOWNLOAD_DIR, filename, as_attachment=True)


# ── Download worker ───────────────────────────────────────────────────────────
def run_download(job_id: str, url: str, preset_key: str):
    job = jobs[job_id]
    last_filename = [None]

    def progress_hook(d):
        if d["status"] == "downloading":
            raw_pct = d.get("_percent_str", "0%").strip().replace("%", "")
            try:
                pct = float(raw_pct)
            except ValueError:
                pct = 0
            job.update({
                "status": "downloading",
                "percent": pct,
                "speed": d.get("_speed_str", "").strip(),
                "eta": d.get("_eta_str", "").strip(),
            })
        elif d["status"] == "finished":
            last_filename[0] = Path(d["filename"]).name
            job["status"] = "processing"

    opts = {
        **PRESETS[preset_key]["opts"],
        "outtmpl": str(DOWNLOAD_DIR / "%(title)s.%(ext)s"),
        "progress_hooks": [progress_hook],
        "quiet": True,
        # Pull cookies from your browser so TikTok/Instagram work
        **({"cookiesfrombrowser": (COOKIE_BROWSER,)} if COOKIE_BROWSER else {}),
    }

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            # Resolve actual output filename
            filename = Path(ydl.prepare_filename(info)).name
            # For audio extraction the extension changes
            if preset_key == "mp3":
                filename = Path(filename).stem + ".mp3"
        job.update({"status": "done", "filename": filename})
    except Exception as e:
        job.update({"status": "error", "error": str(e)})


# ── Run ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"\n🎬 Video Downloader running at http://localhost:5000")
    print(f"📁 Saving files to: {DOWNLOAD_DIR}\n")
    app.run(debug=False, port=5000)
