"""Portable report files with no external dependencies."""

import base64, json, re, zipfile
from pathlib import Path


def render(report, out, lang="zh", theme="command", single_file=False, zip=False):
    if lang not in ("zh", "en") or theme not in ("command", "editorial"):
        raise ValueError
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def asset(name):
        return Path(__file__).with_name(name).read_text(encoding="utf8")

    def save(name, text):
        (out / name).write_text(text, encoding="utf8")

    css = asset("report.css")
    js = asset("report.js")
    save("report.css", css)
    save("report.js", js)
    source = asset("index.html").replace("LANG", lang).replace("THEME", theme)
    data = (
        json.dumps(report, ensure_ascii=False, allow_nan=False)
        .replace("&", r"\u0026")
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
    )
    save("report.json", data)
    save("index.html", source.replace("DATA", data))
    media = set(re.findall(r'"screenshot": "(media/shot-\d+\.png)"', data))
    if single_file:
        source = source.replace(
            '<link rel="stylesheet" href="report.css">', "<style>" + css + "</style>"
        ).replace('<script src="report.js"></script>', "<script>" + js + "</script>")
        for name in media:
            uri = (
                "data:image/png;base64,"
                + base64.b64encode((out / name).read_bytes()).decode()
            )
            data = data.replace('"' + name + '"', '"' + uri + '"')
        save("playtest-report.html", source.replace("DATA", data))
    if zip:
        with zipfile.ZipFile(
            out / "playtest-report.zip", "w", zipfile.ZIP_DEFLATED
        ) as archive:
            archive.writestr(".nojekyll", "")
            for name in [
                "index.html",
                "report.css",
                "report.js",
                "report.json",
                *sorted(media),
            ]:
                archive.write(out / name, name)
    return out / "index.html"
