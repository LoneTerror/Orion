from aiohttp import web
import wavelink

from engine.lyrics import get_synced_line_window
from shared.config import WEB_HOST, WEB_PORT, log

_HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Orion — Live Now Playing</title>
<style>
  :root {
    --bg: #0b0e14;
    --card: #141923;
    --border: #232a38;
    --text: #e6edf3;
    --muted: #8b949e;
    --accent: #58a6ff;
    --green: #3fb950;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
    background: var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 24px 16px;
  }
  .container { max-width: 780px; margin: 0 auto; }
  header {
    display: flex; align-items: center; justify-content: space-between;
    margin-bottom: 20px; padding-bottom: 12px; border-bottom: 1px solid var(--border);
  }
  header h1 { font-size: 1.25rem; font-weight: 700; display: flex; gap: 8px; align-items: center; }
  .meta { font-size: 0.85rem; color: var(--muted); }
  .card {
    background: var(--card); border: 1px solid var(--border); border-radius: 12px;
    padding: 18px; margin-bottom: 16px;
  }
  .guild-head {
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 14px; font-size: 0.9rem; color: var(--muted);
  }
  .badges { display: flex; gap: 6px; flex-wrap: wrap; }
  .badge {
    font-size: 0.75rem; padding: 2px 8px; border-radius: 999px;
    background: #1f2735; border: 1px solid var(--border); color: var(--accent);
  }
  .now-playing { display: flex; gap: 16px; align-items: center; }
  .art {
    width: 84px; height: 84px; border-radius: 8px; object-fit: cover;
    background: #1d2330; flex-shrink: 0;
  }
  .track-info { flex: 1; min-width: 0; }
  .title { font-size: 1.1rem; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .author { font-size: 0.9rem; color: var(--muted); margin-top: 2px; }
  .req { font-size: 0.8rem; color: var(--muted); margin-top: 4px; }
  .progress-wrap { margin-top: 12px; }
  .bar-bg { height: 6px; background: #232a38; border-radius: 999px; overflow: hidden; }
  .bar-fill { height: 100%; background: var(--green); width: 0%; transition: width 0.4s linear; }
  .time-row { display: flex; justify-content: space-between; font-size: 0.78rem; color: var(--muted); margin-top: 4px; }
  .queue-title { font-size: 0.85rem; font-weight: 600; color: var(--muted); margin: 16px 0 8px; text-transform: uppercase; letter-spacing: 0.04em; }
  .queue-list { list-style: none; }
  .queue-item {
    display: flex; justify-content: space-between; gap: 12px;
    padding: 7px 0; border-top: 1px solid var(--border); font-size: 0.88rem;
  }
  .queue-item span:first-child { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .queue-item span:last-child { color: var(--muted); flex-shrink: 0; }
  .empty { text-align: center; color: var(--muted); padding: 48px 16px; }
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>🎵 <span id="bot-name">Orion</span></h1>
    <div class="meta" id="bot-meta">Connecting…</div>
  </header>
  <div id="players"></div>
</div>
<script>
const fmt = (ms) => {
  const s = Math.max(0, Math.floor((ms || 0) / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}` : `${m}:${String(sec).padStart(2,'0')}`;
};
const esc = (str) => String(str || '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

let lastData = null;
let lastFetched = 0;

function render() {
  if (!lastData) return;
  document.getElementById('bot-name').textContent = lastData.bot_name || 'Orion';
  document.getElementById('bot-meta').textContent = `${lastData.guilds_count} server(s) • ${lastData.latency_ms} ms`;

  const root = document.getElementById('players');
  if (!lastData.players.length) {
    root.innerHTML = '<div class="card empty">No active voice sessions right now.</div>';
    return;
  }
  const elapsed = Date.now() - lastFetched;
  root.innerHTML = lastData.players.map(p => {
    const badges = [];
    if (p.paused) badges.push('⏸ Paused');
    if (p.loop_mode && p.loop_mode !== 'OFF') badges.push(`🔁 Loop: ${p.loop_mode}`);
    if (p.ai_mode) badges.push('🤖 AI Radio');
    if (p.stay_247) badges.push('♾️ 24/7');
    if (p.active_filter && p.active_filter !== 'off') badges.push(`🎛️ ${p.active_filter}`);

    let npHtml = '<div class="empty" style="padding:16px 0">Idle in voice channel.</div>';
    if (p.current) {
      const pos = p.paused ? p.current.position_ms : Math.min(p.current.length_ms, p.current.position_ms + elapsed);
      const pct = p.current.length_ms > 0 ? Math.min(100, (pos / p.current.length_ms) * 100) : 0;
      const art = p.current.artwork ? `<img class="art" src="${esc(p.current.artwork)}" alt="" />` : '<div class="art"></div>';
      npHtml = `
        <div class="now-playing">
          ${art}
          <div class="track-info">
            <div class="title">${esc(p.current.title)}</div>
            <div class="author">${esc(p.current.author)}</div>
            <div class="req">Requested by ${esc(p.current.requester)}</div>
            ${p.current.lyric ? `<div class="req" style="color:var(--accent);margin-top:6px;">🎤 ${esc(p.current.lyric)}</div>` : ''}
            <div class="progress-wrap">
              <div class="bar-bg"><div class="bar-fill" style="width:${pct.toFixed(1)}%"></div></div>
              <div class="time-row"><span>${fmt(pos)}</span><span>${fmt(p.current.length_ms)}</span></div>
            </div>
          </div>
        </div>`;
    }

    const qHtml = p.queue.length
      ? `<div class="queue-title">Up Next (${p.queue.length})</div><ul class="queue-list">${
          p.queue.slice(0, 15).map((q, i) => `<li class="queue-item"><span>${i + 1}. ${esc(q.title)}</span><span>${fmt(q.length_ms)}</span></li>`).join('')
        }</ul>`
      : '';

    return `
      <div class="card">
        <div class="guild-head">
          <span><strong>${esc(p.guild_name)}</strong> • #${esc(p.channel_name)}</span>
          <div class="badges">${badges.map(b => `<span class="badge">${esc(b)}</span>`).join('')}</div>
        </div>
        ${npHtml}
        ${qHtml}
      </div>`;
  }).join('');
}

async function poll() {
  try {
    const res = await fetch('/api/status');
    lastData = await res.json();
    lastFetched = Date.now();
    render();
  } catch (e) {}
}
poll();
setInterval(poll, 2500);
setInterval(render, 1000);
</script>
</body>
</html>
"""


class WebViewer:
    """Lightweight aiohttp web server exposing live Now Playing and queue status."""

    def __init__(self, bot, host: str = WEB_HOST, port: int = WEB_PORT):
        self.bot = bot
        self.host = host
        self.port = port
        self._runner: web.AppRunner | None = None

    def build_status_payload(self) -> dict:
        players = []
        for vc in getattr(self.bot, "voice_clients", []):
            if not isinstance(vc, wavelink.Player) or not vc.connected:
                continue
            current = None
            if vc.current:
                pos_ms = int(vc.position or 0)
                synced = getattr(vc, "_synced_lyrics", None)
                curr_lyric = None
                if getattr(vc, "live_lyrics", False) and synced:
                    _, curr_lyric, _ = get_synced_line_window(synced, pos_ms)
                current = {
                    "title": vc.current.title,
                    "author": vc.current.author,
                    "uri": vc.current.uri,
                    "artwork": vc.current.artwork,
                    "position_ms": pos_ms,
                    "length_ms": int(vc.current.length or 0),
                    "requester": getattr(vc.current.extras, "requester_name", "Unknown"),
                    "lyric": curr_lyric,
                }
            queue = [
                {
                    "title": t.title,
                    "author": t.author,
                    "length_ms": int(t.length or 0),
                    "requester": getattr(t.extras, "requester_name", "Unknown"),
                }
                for t in list(vc.queue)[:25]
            ]
            players.append(
                {
                    "guild_name": vc.guild.name if vc.guild else "Unknown",
                    "guild_id": vc.guild.id if vc.guild else 0,
                    "channel_name": vc.channel.name if vc.channel else "Voice",
                    "playing": bool(vc.playing),
                    "paused": bool(vc.paused),
                    "loop_mode": getattr(vc, "loop_mode", "OFF"),
                    "ai_mode": bool(getattr(vc, "ai_mode", False)),
                    "stay_247": bool(getattr(vc, "stay_247", False)),
                    "active_filter": getattr(vc, "active_filter", "off"),
                    "current": current,
                    "queue": queue,
                }
            )

        latency = getattr(self.bot, "latency", 0.0) or 0.0
        return {
            "bot_name": self.bot.user.name if self.bot.user else "Orion",
            "guilds_count": len(getattr(self.bot, "guilds", [])),
            "latency_ms": round(latency * 1000),
            "players": players,
        }

    async def _handle_index(self, request: web.Request) -> web.Response:
        return web.Response(text=_HTML_PAGE, content_type="text/html")

    async def _handle_status(self, request: web.Request) -> web.Response:
        return web.json_response(self.build_status_payload())

    async def start(self) -> None:
        app = web.Application()
        app.router.add_get("/", self._handle_index)
        app.router.add_get("/api/status", self._handle_status)

        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        site = web.TCPSite(runner, self.host, self.port)
        await site.start()
        self._runner = runner
        log.info(f"[WebViewer] Listening on http://{self.host}:{self.port}")

    async def stop(self) -> None:
        if self._runner is not None:
            await self._runner.cleanup()
            self._runner = None
