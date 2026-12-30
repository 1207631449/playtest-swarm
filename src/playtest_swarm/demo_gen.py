"""One declarative source for the headless and playable editions."""

import json
from pathlib import Path


def mist_manor(clean=False):
    rooms = {}

    def room(name, prompt, *choices):
        rooms[name] = dict(prompt=prompt, choices=list(choices))

    def c(text, target, when=None, **kw):
        return dict(text=text, target=target, when=when, **kw)

    room(
        "foyer",
        "迷雾古宅 · Mist Manor",
        c("奔向花园 · Garden", "garden", default=True),
        c("搜查地下室 · Cellar", "cellar"),
        c("质问管家 · Confront", "butler_hall", set={"suspicion": 2}),
        c("阅读藏书 · Library", "library"),
        c("查看保险库 · Vault", "vault_dial"),
        c(
            "锁上地下室，前往阁楼 · Lock cellar",
            "attic_door",
            set={"basement_locked": True},
        ),
    )
    room(
        "garden",
        "雾中有一束光 · A light beyond the fog",
        c("离开 · Escape", "ending_escape"),
        c(
            "等待黎明 · Dawn",
            "ending_true_dawn",
            f"sanity >= {4 if clean else 5} and has_lantern == true",
        ),
    )
    room(
        "cellar",
        "黄铜钥匙在灯下 · A brass key",
        c(
            "拾取钥匙和提灯 · Take both",
            "attic_door",
            set={
                "has_brass_key": True,
                "has_lantern": True,
                "inventory": 2,
                "sanity": 4,
            },
        ),
    )
    room(
        "attic_door",
        "门被反锁了 · Bolted",
        c("打开阁楼 · Unlock", "attic", "has_brass_key"),
        c("返回地下室 · Return", "cellar", None if clean else "not basement_locked"),
    )
    room("attic", "风吹开了窗 · An open window", c("爬下花架 · Climb", "garden"))
    room(
        "library",
        "书架后有拉杆 · A hidden lever",
        c("拉动暗杆 · Pull lever", "crypt" if clean else "secret_crypt_v2"),
    )
    if clean:
        room("crypt", "密室 · Crypt", c("走向出口 · Exit", "garden"))
    room(
        "butler_hall",
        "您怀疑我？ · You suspect me?",
        c("追问管家 · Question", "clock_riddle", "suspicion >= 2"),
        c("道歉 · Apologize", "garden", None if clean else "suspicion < 2"),
    )
    room(
        "clock_riddle", "午夜又至 · Midnight again", c("询问钟声 · Ask", "butler_hall")
    )
    if clean:
        room(
            "vault_dial",
            "月亮符文是钥匙 · Choose the moon",
            c("按下月亮 · Moon", "ending_silver", clue_hint="Moon"),
        )
    else:
        room(
            "vault_dial",
            "…",
            *(c("符文 " + r, "vault_dial", noisy=True) for r in "ⅠⅡⅢ"),
            c("检查暗格", "vault_dial", dead_noop=True),
            c("撬开锁 · Force lock", "ending_silver"),
        )
    for k, v in [
        ("escape", "逃出生天 · Escape"),
        ("silver", "银色遗产 · Silver"),
        ("true_dawn", "真正黎明 · True dawn"),
    ]:
        rooms["ending_" + k] = {"ending": True, "ending_title": v}
    return dict(
        title="迷雾古宅 / Mist Manor",
        start="foyer",
        vars=dict(
            sanity=3,
            inventory=0,
            suspicion=0,
            basement_locked=False,
            has_brass_key=False,
            has_lantern=False,
        ),
        rooms=rooms,
    )


def generate(out, clean=False):
    path = Path(out) / "mist_manor"
    path.mkdir(parents=True, exist_ok=True)
    spec = mist_manor(clean)
    data = json.dumps(spec, ensure_ascii=False, indent=2)
    target = path / "game.json"
    target.write_text(data, encoding="utf8")
    try:
        import yaml

        (path / "game.yaml").write_text(
            yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf8"
        )
    except ImportError:
        pass
    (path / "index.html").write_text(GAME.replace("SPEC", data), encoding="utf8")
    return target


GAME = """<!doctype html><html lang="zh"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Mist Manor</title>
<style>body{margin:10vh auto;width:min(90%,620px);background:radial-gradient(ellipse at top,#293935,#101317 80%) fixed;color:#eddcaa;font:18px Georgia}main{padding:8%;border:1px solid #987;background:#1119}button{display:block;background:#ffffff08;color:inherit;font:inherit;padding:14px;margin:9px 0;width:100%;border:1px solid #987;cursor:pointer}button:hover{background:#8764}small{letter-spacing:4px}pre{white-space:pre-wrap;font-size:13px;color:#abd2ca}</style>
<main><small>MIST MANOR / 1897</small><h1 id="title"></h1><pre></pre><div id="choices"></div><b id="finish" hidden>终 · THE END</b></main>
<script>
const game=SPEC, v=window.gameVars=game.vars;
function play(id){
 const s=game.rooms[id];
 if(!s)throw new ReferenceError(id+' is not defined');
 document.body.dataset.state=id;
 document.querySelector('h1').textContent=s.prompt||s.ending_title;
 document.querySelector('pre').textContent=Object.entries(v).map(([k,x])=>k+' '+x).join('   ');
 document.querySelector('#finish').hidden=!s.ending;
 const list=document.querySelector('#choices'); list.replaceChildren();
 for(const c of s.choices||[]){
 if(c.when&&!({'has_brass_key':v.has_brass_key,'not basement_locked':!v.basement_locked,'suspicion >= 2':v.suspicion>=2,'suspicion < 2':v.suspicion<2,'sanity >= 5 and has_lantern == true':v.sanity>=5&&v.has_lantern,'sanity >= 4 and has_lantern == true':v.sanity>=4&&v.has_lantern})[c.when])continue;
 const b=document.createElement('button');b.textContent=c.text;
 b.onclick=()=>{if(!c.dead_noop){Object.assign(v,c.set);play(c.target)}};list.append(b);
 }}
 play(game.start);
</script></html>"""
