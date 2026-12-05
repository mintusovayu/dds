from __future__ import annotations

import json
from pathlib import Path

THEMES = {
    "Dark": {
        "role": "default", "mood": "Нейтральный графит, холодный голубой акцент. Базовая тема для длинной работы.",
        "bg": "#0D1015", "panel": "#12161D", "surface": "#181E27", "raised": "#202733",
        "line": "#29313D", "lineStrong": "#3A4554", "text": "#E6EDF3", "secondary": "#B8C4D0",
        "muted": "#93A1B1", "accent": "#6CB6FF", "accentHover": "#8CC8FF", "accentSoft": "#16324D",
        "button": "#2563A8", "buttonHover": "#2F75C0", "onAccent": "#FFFFFF",
        "selected": "#1B3A5C", "success": "#7EE787", "warning": "#E3B341", "danger": "#FF7B72",
        "code": "#79C0FF", "focus": "#6CB6FF", "status": "#0A0E13", "statusText": "#C7D2DE",
    },
    "Coffee": {
        "role": "warm", "mood": "Эспрессо и карамель. Тёплая тема для вечерней работы и меньшей нагрузки на глаза.",
        "bg": "#14100D", "panel": "#1D1713", "surface": "#261E18", "raised": "#30251D",
        "line": "#3B2E24", "lineStrong": "#4F3D30", "text": "#F2E7DC", "secondary": "#D8C6B4",
        "muted": "#B9A696", "accent": "#E0A45E", "accentHover": "#F0B978", "accentSoft": "#3B2A1D",
        "button": "#8A5A2B", "buttonHover": "#9A6532", "onAccent": "#FFFFFF",
        "selected": "#4A3322", "success": "#A8C69F", "warning": "#E8B86A", "danger": "#E07A5F",
        "code": "#E6B980", "focus": "#E0A45E", "status": "#100C0A", "statusText": "#D8C6B4",
    },
    "Green": {
        "role": "nature", "mood": "Хвойная глубина и мягкая мята. Спокойная тема для анализа и чтения.",
        "bg": "#08120E", "panel": "#0F1D16", "surface": "#15271E", "raised": "#1D3327",
        "line": "#244434", "lineStrong": "#345C47", "text": "#E3F5E9", "secondary": "#C2DFCE",
        "muted": "#98B9A6", "accent": "#68D391", "accentHover": "#8AE3AB", "accentSoft": "#163A28",
        "button": "#2F7D55", "buttonHover": "#286745", "onAccent": "#FFFFFF",
        "selected": "#184D34", "success": "#86EFAC", "warning": "#FBBF24", "danger": "#FB7185",
        "code": "#6EE7B7", "focus": "#68D391", "status": "#06100B", "statusText": "#C2DFCE",
    },
    "Nord": {
        "role": "arctic", "mood": "Полярная ночь и лёд. Сдержанная низкая насыщенность, классическая Nord-палитра.",
        "bg": "#12151B", "panel": "#191E25", "surface": "#222831", "raised": "#2A313C",
        "line": "#252D37", "lineStrong": "#435064", "text": "#ECEFF4", "secondary": "#D8DEE9",
        "muted": "#A3AEC2", "accent": "#88C0D0", "accentHover": "#9FD3E0", "accentSoft": "#3B4C5E",
        "button": "#4C6A92", "buttonHover": "#456083", "onAccent": "#FFFFFF",
        "selected": "#303B49", "success": "#A3BE8C", "warning": "#EBCB8B", "danger": "#E39A9F",
        "code": "#8FBCBB", "focus": "#88C0D0", "status": "#2E3440", "statusText": "#D8DEE9",
        "dangerButton": "#8F3F47",
    },
    "Ocean": {
        "role": "signature", "mood": "Глубина и бирюза. Фирменная тема DDS; принята как основная океанская.",
        "bg": "#06131C", "panel": "#0A1D2A", "surface": "#102B3A", "raised": "#143545",
        "line": "#1D4656", "lineStrong": "#2A5A6A", "text": "#E6F7FA", "secondary": "#C9E7EC",
        "muted": "#8FB6C1", "accent": "#2DD4BF", "accentHover": "#5EEAD4", "accentSoft": "#0F3A3C",
        "button": "#0F766E", "buttonHover": "#118A80", "onAccent": "#FFFFFF",
        "selected": "#0F4C5C", "success": "#5EEAD4", "warning": "#FBBF24", "danger": "#FB7185",
        "code": "#67E8F9", "focus": "#2DD4BF", "status": "#08222D", "statusText": "#C9E7EC",
        "dangerButton": "#9F1239",
    },
}

def lum(h: str) -> float:
    h = h.lstrip("#")
    vals = [int(h[i:i+2], 16) / 255 for i in (0, 2, 4)]
    def f(c: float) -> float:
        return c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4

    return .2126 * f(vals[0]) + .7152 * f(vals[1]) + .0722 * f(vals[2])

def contrast(a: str, b: str) -> float:
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + .05) / (y + .05)

def css_vars(t: dict) -> str:
    keys = ["bg","panel","surface","raised","line","lineStrong","text","secondary","muted","accent","accentHover","accentSoft","button","buttonHover","onAccent","selected","success","warning","danger","dangerButton","code","focus","status","statusText"]
    return ";".join(f"--{k}:{t[k]}" for k in keys if k in t)

cards = []
for name, t in THEMES.items():
    swatches = [
        ("bg", t["bg"]), ("panel", t["panel"]), ("surface", t["surface"]),
        ("line", t["line"]), ("text", t["text"]), ("muted", t["muted"]),
        ("accent", t["accent"]), ("button", t["button"]),
    ]
    sw_html = "".join(
        f'<div class="sw"><i style="background:{val}"></i><span>{label}</span><em>{val}</em></div>'
        for label, val in swatches
    )
    ratios = [
        ("text / bg", contrast(t["text"], t["bg"])),
        ("muted / panel", contrast(t["muted"], t["panel"])),
        ("accent / bg", contrast(t["accent"], t["bg"])),
    ]
    ratio_html = "".join(
        f'<span class="ratio"><b>{v:.1f}</b>{n}</span>' for n, v in ratios
    )
    cards.append(f'''
<article class="theme" style="{css_vars(t)}">
  <div class="thead"><div class="orb"></div><div><h2>{name}</h2><div class="role">{t["role"]}</div></div><span class="badge">{'уже есть' if name == 'Ocean' else 'схема'}</span></div>
  <p class="mood">{t["mood"]}</p>
  <div class="swatches">{sw_html}</div>
  <div class="ratios">{ratio_html}</div>
  <div class="mini">
    <div class="mtop"><span class="mdot"></span><b>DDS</b><span class="mdb">schema 29</span><span class="mtools">⌘K</span></div>
    <div class="msearch"><span>гидро</span><button>→</button></div>
    <div class="mchips"><span>гидро ×</span><span>TQR ×</span><span>FD ×</span></div>
    <div class="mtable"><div class="mhead"><span>ДОКУМЕНТ</span><span>СТР.</span></div>
      <div class="mrow active"><div><b>1800-7610-281-TQR-003</b><em>Замечание по гидроизоляции</em><small>…<mark>гидро</mark>-изоляция 2076,0 м²…</small></div><span>18</span></div>
      <div class="mrow"><div><b>1800-8220-220-TQR-078</b><em>Мембрана гидроизоляционная</em><small>Изоспан АМ <mark>гидро</mark>-ветрозащита…</small></div><span>1</span></div>
      <div class="mrow"><div><b>1800-3230-220-MTO-062</b><em>Ведомость материалов</em><small>…включая всю <mark>гидро</mark>-изоляцию…</small></div><span>1</span></div>
    </div>
    <div class="mstatus"><span>● индекс</span><span>154k</span><span class="mright">admin</span></div>
  </div>
</article>''')

html = f'''<!doctype html><html lang="ru"><head><meta charset="utf-8"><style>
*{{box-sizing:border-box}}body{{margin:0;background:#070b10;color:#c9d6df;font-family:"Inter","Segoe UI",system-ui,sans-serif;font-size:11px;-webkit-font-smoothing:antialiased}}
.board{{width:1720px;min-height:0;padding:30px 36px;background:radial-gradient(900px 500px at 10% -10%,rgba(108,182,255,.06),transparent 60%),#070b10}}
header{{display:flex;align-items:flex-end;justify-content:space-between;border-bottom:1px solid #23303b;padding-bottom:14px;margin-bottom:16px}}
.kicker{{font-size:9px;letter-spacing:.2em;text-transform:uppercase;color:#6cb6ff;font-weight:700}}h1{{font-size:23px;letter-spacing:-.04em;margin:6px 0 0;color:#eef5fa}}header .meta{{text-align:right;font-size:9px;color:#758796;line-height:1.7}}header .meta b{{color:#c9d6df;font-weight:500}}
.grid{{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}}
.theme{{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:10px;min-width:0;box-shadow:0 12px 30px rgba(0,0,0,.18);display:flex;flex-direction:column;gap:8px}}
.thead{{display:flex;align-items:center;gap:8px}}.orb{{width:22px;height:22px;border-radius:50%;background:radial-gradient(circle at 30% 25%,var(--accent),var(--button));box-shadow:0 0 0 1px var(--line),0 0 14px color-mix(in srgb,var(--accent) 35%,transparent)}}.thead h2{{font-size:14px;letter-spacing:-.03em;margin:0;color:var(--text)}}.role{{font-size:8px;color:var(--muted);text-transform:uppercase;letter-spacing:.08em}}.badge{{margin-left:auto;font-size:7px;color:var(--accent);border:1px solid var(--lineStrong);background:var(--accentSoft);border-radius:3px;padding:2px 4px;white-space:nowrap}}
.mood{{font-size:9px;line-height:1.45;color:var(--muted);margin:0;min-height:40px}}
.swatches{{display:grid;grid-template-columns:repeat(4,1fr);gap:3px}}.sw{{min-width:0}}.sw i{{display:block;height:18px;border-radius:2px;border:1px solid var(--line)}}.sw span{{display:block;font-size:7px;color:var(--muted);margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}.sw em{{display:block;font:6px var(--mono);font-style:normal;color:var(--muted);opacity:.8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.ratios{{display:flex;gap:4px;flex-wrap:wrap;border-top:1px solid var(--line);border-bottom:1px solid var(--line);padding:5px 0}}.ratio{{font-size:7px;color:var(--muted);display:flex;align-items:center;gap:3px;white-space:nowrap}}.ratio b{{font:7px var(--mono);color:var(--success);background:var(--accentSoft);padding:1px 3px;border-radius:2px}}
.mini{{background:var(--panel);border:1px solid var(--line);border-radius:4px;overflow:hidden;margin-top:1px}}
.mtop{{height:20px;display:flex;align-items:center;gap:5px;padding:0 6px;background:var(--surface);border-bottom:1px solid var(--line)}}.mdot{{width:5px;height:5px;border-radius:50%;background:var(--accent)}}.mtop b{{font-size:8px;color:var(--text)}}.mdb{{font-size:7px;color:var(--muted)}}.mtools{{margin-left:auto;font:7px var(--mono);color:var(--muted)}}
.msearch{{height:25px;display:flex;align-items:center;justify-content:space-between;margin:5px;padding:0 6px;background:var(--surface);border:1px solid var(--line);border-radius:2px;color:var(--text);font-size:9px}}.msearch button{{width:20px;height:17px;border:0;border-radius:2px;background:var(--button);color:var(--onAccent);font-size:9px}}
.mchips{{display:flex;gap:3px;padding:0 5px 5px}}.mchips span{{font-size:6px;color:var(--accent);border:1px solid var(--lineStrong);background:var(--accentSoft);border-radius:2px;padding:1px 3px;white-space:nowrap}}
.mtable{{border-top:1px solid var(--line)}}.mhead{{display:flex;justify-content:space-between;padding:3px 5px;font-size:6px;letter-spacing:.06em;color:var(--muted);background:var(--surface)}}.mrow{{display:flex;justify-content:space-between;gap:4px;padding:4px 5px;border-top:1px solid var(--line);min-height:39px}}.mrow.active{{background:var(--selected);box-shadow:inset 2px 0 0 var(--accent)}}.mrow b{{display:block;font:7px var(--mono);color:var(--accent);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:500}}.mrow em{{display:block;font-size:7px;font-style:normal;color:var(--text);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:1px}}.mrow small{{display:block;font-size:6px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}}.mrow mark{{background:var(--accentSoft);color:var(--text);border-radius:1px;padding:0 1px}}.mrow>span{{font:7px var(--mono);color:var(--muted);flex:none}}
.mstatus{{height:17px;display:flex;align-items:center;gap:6px;padding:0 6px;background:var(--status);border-top:1px solid var(--line);font-size:6px;color:var(--statusText)}}.mstatus .mright{{margin-left:auto;color:var(--muted)}}
.legend{{display:grid;grid-template-columns:2.2fr 1fr;gap:12px;margin-top:14px;border-top:1px solid #23303b;padding-top:12px}}
.legend h3{{font-size:9px;letter-spacing:.13em;text-transform:uppercase;color:#6cb6ff;margin:0 0 7px}}.tokens{{display:grid;grid-template-columns:repeat(5,1fr);gap:6px}}.token{{border:1px solid #23303b;border-radius:4px;padding:6px 7px;background:#0d131a}}.token b{{display:block;font:7px var(--mono);color:#c9d6df;font-weight:500}}.token span{{display:block;font-size:7px;color:#758796;margin-top:2px}}.rules{{display:grid;gap:4px}}.rule{{font-size:8px;color:#8b9aa7;line-height:1.45}}.rule b{{color:#c9d6df;font-weight:600}}
.foot{{display:flex;justify-content:space-between;align-items:center;margin-top:12px;font-size:7px;color:#5e7180}}
.foot b{{color:#6cb6ff;font-weight:500}}
</style></head><body><div class="board"><header><div><div class="kicker">DDS · color system</div><h1>Пять тем — одна семантика</h1></div><div class="meta"><b>Dark · Coffee · Green · Nord · Ocean</b><br>семантические токены · контраст AA<br>2026-12-02</div></header><section class="grid">{''.join(cards)}</section>
<section class="legend"><div><h3>Семантические роли</h3><div class="tokens"><div class="token"><b>bg / panel / surface</b><span>глубина фона</span></div><div class="token"><b>line / lineStrong</b><span>границы и фокус</span></div><div class="token"><b>text / muted</b><span>основной и вторичный</span></div><div class="token"><b>accent / button</b><span>действие и ссылка</span></div><div class="token"><b>success / warning / danger</b><span>статусы</span></div></div></div><div><h3>Правила</h3><div class="rules"><div class="rule"><b>Одна геометрия.</b> Меняются только цветовые токены.</div><div class="rule"><b>Один акцент.</b> Не смешивать два акцентных цвета в теме.</div><div class="rule"><b>Контраст.</b> Текст ≥ 7:1, вторичный ≥ 4.5:1, кнопка ≥ 4.5:1.</div></div></div></section><div class="foot"><span>DDS · Deep Doc Search · theme tokens</span><span>Ocean — <b>уже есть</b>; остальные — новые схемы</span></div></div></body></html>'''
Path(__file__).with_name("theme-board.html").write_text(html, encoding="utf-8")
Path(__file__).with_name("theme-tokens.json").write_text(json.dumps(THEMES, ensure_ascii=False, indent=2), encoding="utf-8")
