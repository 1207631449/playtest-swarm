"""Single-user loopback studio. No persistent configuration or access log."""

import io, json, mimetypes, re, tempfile, webbrowser, zipfile
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from threading import Lock
from urllib.parse import urlsplit, parse_qs, unquote
from .cli import execute
from .demo_gen import mist_manor
from .personas import PERSONAS

LIMIT = 12 * 1024 * 1024
ASSETS = Path(__file__).with_name("studio")
EXPORTS = {
    "/api/export-html": "playtest-report.html",
    "/api/export-zip": "playtest-report.zip",
}
SUFFIXES = (".json", ".yaml", ".yml", ".md", ".html")


def valid_path(name):
    return (
        name
        and not any(c in name for c in "\\:\0")
        and all(
            part not in ("", ".", "..")
            and not part.endswith((" ", "."))
            and not re.match(r"(?i)^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)", part)
            for part in name.split("/")
        )
    )


def upload(root, name, data):
    if not valid_path(name) or "/" in name:
        raise ValueError
    root.mkdir()
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if (
                len(z.infolist()) > 512
                or sum(i.file_size for i in z.infolist()) > 4 * LIMIT
            ):
                raise ValueError
            for item in z.infolist():
                if not valid_path(item.filename.rstrip("/")) or item.flag_bits & 1:
                    raise ValueError
                if item.is_dir():
                    continue
                file = root / item.filename
                if not file.resolve().is_relative_to(root.resolve()):
                    raise ValueError
                file.parent.mkdir(parents=True, exist_ok=True)
                with file.open("xb") as f:
                    f.write(z.read(item))
        files = sorted(
            (f for f in root.rglob("*") if f.suffix.lower() in SUFFIXES),
            key=lambda f: (
                f.name not in ("story.json", "game.json", "index.html"),
                len(f.parts),
                f.name,
            ),
        )
        target = files[0]
    elif name.lower().endswith(SUFFIXES):
        target = root / name
        target.write_bytes(data)
    else:
        raise ValueError
    if (
        target.suffix.lower() == ".html"
        and b"<tw-storydata" not in target.read_bytes().lower()
    ):
        if target.name != "index.html":
            target.rename(target.with_name("index.html"))
        return target.parent
    return target


class Studio(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, port):
        super().__init__(("127.0.0.1", port), Handler)
        self.temp = tempfile.TemporaryDirectory(prefix=".studio-", dir=Path.cwd())
        self.root = Path(self.temp.name)
        self.target = None
        self.out = None
        self.name = ""
        self.serial = 0
        self.lock = Lock()

    def server_close(self):
        super().server_close()
        if hasattr(self, "temp"):
            self.temp.cleanup()


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def log_message(self, *args):
        pass

    def send_data(self, data, kind="application/json", status=200, download=None):
        if not isinstance(data, bytes):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if download:
            self.send_header(
                "Content-Disposition", f'attachment; filename="{download}"'
            )
        self.end_headers()
        self.wfile.write(data)

    def route(self):
        server = self.server
        host = self.headers.get("Host")
        if host not in (
            f"127.0.0.1:{server.server_port}",
            f"localhost:{server.server_port}",
        ):
            return self.send_data({}, status=403)
        for h in ("Origin", "Referer"):
            for value in self.headers.get_all(h, []):
                url = urlsplit(value)
                if url.scheme != "http" or url.netloc != host:
                    return self.send_data({}, status=403)
        if self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
            return self.send_data({}, status=403)
        url = urlsplit(self.path)
        path = unquote(url.path)
        if url.netloc or url.scheme or ".." in path or "\\" in path:
            return self.send_data({}, status=403)
        if self.command == "GET":
            if path == "/api/state":
                return self.send_data(
                    dict(
                        game=server.name,
                        personas=list(PERSONAS),
                        persona_details=[
                            dict(id=k, name=v.name, goal=v.goal)
                            for k, v in PERSONAS.items()
                        ],
                        ready=bool(server.out),
                    )
                )
            if path in ("/", "/studio.js", "/studio.css"):
                file = ASSETS / (path[1:] or "index.html")
            elif server.out and path in EXPORTS:
                file = server.out / EXPORTS[path]
            elif server.out and re.fullmatch(
                "/report/(index[.]html|report[.](js|css|json)|media/shot-[0-9]+[.]png)?",
                path,
            ):
                file = server.out / (path[8:] or "index.html")
            else:
                return self.send_data({}, status=404)
            if not file.is_file():
                return self.send_data({}, status=404)
            return self.send_data(
                file.read_bytes(),
                mimetypes.guess_type(file.name)[0] or "application/octet-stream",
                download=EXPORTS.get(path),
            )
        size = int(self.headers.get("Content-Length", 0))
        if size < 0 or size > LIMIT or "Transfer-Encoding" in self.headers:
            return self.send_data({}, status=413)
        body = self.rfile.read(size)
        server.serial += 1
        if path == "/api/run":
            if server.target is None:
                return self.send_data({}, status=409)
            options = json.loads(body or b"{}")
            allowed = "personas runs_per_persona max_steps seed lang theme llm_provider llm_model llm_base_url llm_api_key".split()
            if (
                set(options) - set(allowed)
                or not 1 <= options.get("max_steps", 40) <= 200
                or not 1 <= options.get("runs_per_persona", 3) <= 10
                or len(options.get("personas", [])) > 5
            ):
                raise ValueError
            if options.get("llm_provider", "none") not in ("none", "openai", "gemini"):
                raise ValueError
            if options.get("llm_provider", "none") != "none" and not options.get(
                "llm_api_key"
            ):
                raise ValueError
            out = server.root / str(server.serial)
            report = execute(server.target, out, single_file=True, zip=True, **options)
            server.out = out
            return self.send_data(
                dict(
                    summary={
                        k: report[k]
                        for k in ("health", "grade", "counts", "coverage", "warnings")
                    },
                    report_url="/report/",
                )
            )
        if path == "/api/load-demo":
            server.target = mist_manor()
            server.name = "Mist Manor"
        elif path == "/api/upload-game":
            name = parse_qs(url.query)["filename"][0]
            server.target = upload(server.root / str(server.serial), name, body)
            server.name = name
        else:
            return self.send_data({}, status=404)
        server.out = None
        self.send_data(dict(game=server.name))

    def do_GET(self):
        try:
            with self.server.lock:
                self.route()
        except Exception:
            self.send_data({"error": "Invalid request or game"}, status=400)

    do_POST = do_GET


def serve(port=18095, no_browser=False):
    for candidate in range(port, min(port + 100, 65536)):
        try:
            server = Studio(candidate)
            break
        except OSError:
            continue
    else:
        raise OSError("No available Studio port")
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if not no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
