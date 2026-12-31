import http from "node:http";
import { execFile } from "node:child_process";
import { promisify } from "node:util";

const execFileAsync = promisify(execFile);
const PORT = Number(process.env.ENGINE_PORT || 8787);
const JS_RUNTIME = process.env.YTDLP_JS_RUNTIME || "node";

async function runYtDlp(args) {
  // Pass --js-runtimes so yt-dlp can solve YouTube JS bot-detection challenges
  const fullArgs = ["--js-runtimes", JS_RUNTIME, "--no-warnings", ...args];
  const { stdout } = await execFileAsync("yt-dlp", fullArgs, { maxBuffer: 10 * 1024 * 1024 });
  return stdout;
}

function readJsonBody(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", (chunk) => (body += chunk));
    req.on("end", () => {
      try {
        resolve(body ? JSON.parse(body) : {});
      } catch (err) {
        reject(err);
      }
    });
  });
}

const server = http.createServer(async (req, res) => {
  res.setHeader("Content-Type", "application/json");

  if (req.method === "GET" && req.url === "/health") {
    res.end(JSON.stringify({ ok: true, engine: "js-ytdlp", js_runtime: JS_RUNTIME }));
    return;
  }

  if (req.method === "POST" && req.url === "/search") {
    try {
      const { query = "" } = await readJsonBody(req);
      const target = query.startsWith("http") || query.includes("search:") ? query : `ytsearch5:${query}`;
      const out = await runYtDlp(["--dump-single-json", "--flat-playlist", target]);
      const data = JSON.parse(out);
      const entries = data.entries ? data.entries : [data];
      const tracks = entries
        .filter(Boolean)
        .map((e) => ({
          title: e.title || "Unknown",
          author: e.uploader || e.channel || "Unknown",
          uri: e.webpage_url || e.url,
          length_ms: Math.round((e.duration || 0) * 1000),
          artwork: e.thumbnail || null,
          source: "youtube",
          stream_url: null,
        }));
      res.end(JSON.stringify({ is_playlist: Boolean(data.entries && query.startsWith("http")), playlist_name: data.title || null, tracks }));
    } catch (err) {
      res.statusCode = 500;
      res.end(JSON.stringify({ error: err.message, tracks: [] }));
    }
    return;
  }

  if (req.method === "POST" && req.url === "/resolve") {
    try {
      const { uri } = await readJsonBody(req);
      const out = await runYtDlp(["-f", "bestaudio/best", "-g", uri]);
      res.end(JSON.stringify({ stream_url: out.trim().split("\n")[0] || null }));
    } catch (err) {
      res.statusCode = 500;
      res.end(JSON.stringify({ error: err.message, stream_url: null }));
    }
    return;
  }

  res.statusCode = 404;
  res.end(JSON.stringify({ error: "Not found" }));
});

server.listen(PORT, "127.0.0.1", () => {
  console.log(`[orion-js-ytdlp] listening on http://127.0.0.1:${PORT} (js_runtime=${JS_RUNTIME})`);
});
