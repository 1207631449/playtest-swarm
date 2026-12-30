"""Live Chromium adapter. Local games must be trusted."""

import hashlib, inspect, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit
from mimetypes import guess_type
from .base import Action, Observation, StepResult, BaseGameAdapter


def serve_game(folder):
    root = Path(folder).resolve()
    if not (root / "index.html").is_file():
        raise ValueError("Expected index.html")

    class Static(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            name = unquote(urlsplit(self.path).path)[1:] or "index.html"
            if (
                self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}"
                or any(x in name for x in ("..", "\\", ":", "\0"))
                or name.startswith("/")
            ):
                return self.send_error(403)
            file = (root / name).resolve()
            if name == "favicon.ico" and not file.is_file():
                self.send_response(204)
                self.end_headers()
                return
            if not file.is_relative_to(root) or not file.is_file():
                return self.send_error(404)
            data = file.read_bytes()
            total = len(data)
            ctype = guess_type(name)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                spec = rng[6:].split(",")[0].strip()
                start_s, _, end_s = spec.partition("-")
                try:
                    if start_s == "":
                        length = int(end_s)
                        start = max(0, total - length)
                        end = total - 1
                    else:
                        start = int(start_s)
                        end = int(end_s) if end_s else total - 1
                except ValueError:
                    return self.send_error(416)
                if start < 0 or start >= total or end < start:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
                end = min(end, total - 1)
                chunk = data[start : end + 1]
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(total))
            self.end_headers()
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Static)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def controls(page, live):
    return page.locator(
        "#options button:visible:enabled"
        if live
        else 'button:visible:enabled,a[href]:visible,[role="button"]:visible:not([aria-disabled=true]),[data-choice]:visible:not([disabled])'
    )


def settle(page, live, prev_switches=-1):
    page.wait_for_timeout(75)
    if not live:
        return
    if prev_switches >= 0:
        for _ in range(30):
            cur = page.evaluate(
                "() => window.__cutsceneDebug?.switches?.length ?? -1"
            )
            if cur > prev_switches or page.locator("#finish:visible").count():
                break
            page.wait_for_timeout(60)
    for _ in range(45):
        if controls(page, live).count() or page.locator("#finish:visible").count():
            break
        page.evaluate(
            """() => {
          const videos=[...document.querySelectorAll('video')];
          const active=videos.filter(v=>v.style.opacity==='1'||!v.paused);
          for(const v of (active.length?active:videos)){
            v.muted=true; v.playbackRate=8;
            if(Number.isFinite(v.duration)&&v.duration>0&&!v.ended) v.currentTime=v.duration;
          }
        }"""
        )
        page.wait_for_timeout(75)


def start_game(page, url):
    page.goto(url, wait_until="domcontentloaded", timeout=20000)
    live = page.evaluate(
        "() => !!(window.__cutsceneDebug || (document.querySelector('#start') && document.querySelector('#options')))"
    )
    if live and page.locator("#start").is_visible():
        page.locator("#start").click(timeout=2500)
    settle(page, live)
    return live


def replay(url, ids):
    header = "from playwright.sync_api import sync_playwright\n"
    if not url:
        header += (
            """# Usage: python repro.py GAME_DIRECTORY
import sys, threading, atexit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from mimetypes import guess_type
from urllib.parse import unquote, urlsplit
"""
            + inspect.getsource(serve_game)
            + """
server=serve_game(sys.argv[1])
atexit.register(server.server_close)
atexit.register(server.shutdown)
local_url=f"http://127.0.0.1:{server.server_port}/"
"""
        )
    return (
        header
        + "\n".join(inspect.getsource(f) for f in (controls, settle, start_game))
        + f"""
import sys
with sync_playwright() as p:
    browser=p.chromium.launch()
    page=browser.new_page()
    page.on('pageerror',lambda e:print(e))
    page.on('console',lambda m:print(m.text) if m.type=='error' else None)
    page.on('response',lambda r:print(r.status,r.url) if r.status>=400 else None)
    live=start_game(page,{repr(url) if url else 'local_url'})
    for i in {list(map(int,ids))!r}:
        prev=page.evaluate("() => window.__cutsceneDebug?.switches?.length ?? -1") if live else -1
        controls(page,live).nth(i).click(timeout=3000)
        settle(page,live,prev)
    print(page.locator('body').inner_text())
    page.screenshot(path='result.png')
    browser.close()
"""
    )


class BrowserAdapter(BaseGameAdapter):
    def __init__(self, target, media=None):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            raise RuntimeError(
                "Install playtest-swarm[browser] and run playwright install chromium"
            ) from None
        self.server = self.driver = self.browser = self.context = None
        self.media = Path(media or "media")
        self.counter = 0
        try:
            self.url = str(target)
            if not self.url.startswith(("http://", "https://")):
                self.server = serve_game(target)
                self.url = f"http://127.0.0.1:{self.server.server_port}/"
            self.driver = sync_playwright().start()
            self.browser = self.driver.chromium.launch()
        except Exception:
            self.close()
            raise

    def reset(self):
        if self.context:
            self.context.close()
        self.context = self.browser.new_context()
        page = self.page = self.context.new_page()
        page.set_default_timeout(3000)
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on(
            "console",
            lambda m: self.errors.append(m.text) if m.type == "error" else None,
        )
        page.on(
            "response",
            lambda r: (
                self.errors.append(f"{r.status} {r.url}")
                if r.status >= 400 and not r.url.endswith("/favicon.ico")
                else None
            ),
        )
        try:
            self.live = start_game(page, self.url)
        except Exception as e:
            return Observation("load", error=str(e)[:400])
        return self.observe()

    def observe(self):
        try:
            page = self.page
            info = page.evaluate(
                """() => {
             const get=q=>document.querySelector(q)?.innerText||'';
             const st=window.__cutsceneDebug?.state||{};
             return [st.current||st.sceneId||st.scene_id||document.body.dataset.state||get('#chapter'),get('#prompt')||get('body').slice(0,2000),st.vars||window.gameVars||{},get('#badge')||get('#finish'),document.title||'']
            }"""
            )
            name, body, v, title, doc_title = info
            if doc_title and not self.title:
                self.title = str(doc_title)
            labels = controls(page, self.live).evaluate_all(
                "els=>els.map(e=>e.innerText||e.getAttribute('aria-label')||'')"
            )
            digest = hashlib.sha256((page.content() + body).encode()).hexdigest()
            ending = bool(page.locator("#finish:visible,[data-ending]:visible").count())
            if "没有可用选项" in body or ending:
                labels = []
            errors = [e for e in self.errors if "favicon.ico" not in e]
            obs = Observation(
                str(name or digest[:12]),
                body,
                [Action(str(i), t) for i, t in enumerate(labels)],
                v,
                ending,
                title,
                " | ".join(errors)[:500],
                digest,
            )
        except Exception as exc:
            obs = Observation("browser", error=str(exc)[:400])
        if obs.error or obs.ending or not obs.actions:
            self.capture(obs)
        return obs

    def capture(self, obs):
        if obs.screenshot:
            return
        self.counter += 1
        name = f"shot-{self.counter:04}.png"
        self.media.mkdir(parents=True, exist_ok=True)
        try:
            self.page.screenshot(path=self.media / name, timeout=2000)
        except Exception:
            return
        obs.screenshot = "media/" + name

    def step(self, action_id):
        before = self.observe()
        try:
            prev = (
                self.page.evaluate(
                    "() => window.__cutsceneDebug?.switches?.length ?? -1"
                )
                if self.live
                else -1
            )
            controls(self.page, self.live).nth(int(action_id)).click(timeout=3000)
            settle(self.page, self.live, prev)
        except Exception as exc:
            self.errors.append(str(exc))
        after = self.observe()
        return StepResult(after, not after.error and before.key() == after.key())

    def repro_script(self, ids):
        return replay(None if self.server else self.url, ids)

    def close(self):
        try:
            if self.browser:
                self.browser.close()
        finally:
            if self.driver:
                self.driver.stop()
            if self.server:
                self.server.shutdown()
                self.server.server_close()
