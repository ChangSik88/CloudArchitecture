"""kb/ 문서를 한 페이지로 모아 docs/kb.html을 만든다 (규정 확인용 뷰어).

실행: python scripts/build_kb_viewer.py
"""

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "kb"
OUT = ROOT / "docs" / "kb.html"
TYPE_LABEL = {"policy": "규정", "faq": "FAQ", "law": "법령 요지", "case": "상담 사례"}
TYPE_ORDER = ["policy", "faq", "law", "case"]


def inline(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    return re.sub(r"`(.+?)`", r"<code>\1</code>", s)


def md_to_html(md: str) -> str:
    out, in_list, in_table = [], None, False
    for line in md.splitlines():
        t = line.strip()
        if in_list and not re.match(r"^(\d+\.|-)\s", t):
            out.append(f"</{in_list}>")
            in_list = None
        if in_table and not t.startswith("|"):
            out.append("</table>")
            in_table = False
        if not t:
            continue
        if t.startswith("|"):
            cells = [c.strip() for c in t.strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            if not in_table:
                out.append("<table>")
                in_table = True
            out.append("<tr>" + "".join(f"<td>{inline(c)}</td>" for c in cells) + "</tr>")
        elif m := re.match(r"^(#{1,4})\s+(.*)", t):
            lv = min(len(m.group(1)) + 1, 5)
            out.append(f"<h{lv}>{inline(m.group(2))}</h{lv}>")
        elif m := re.match(r"^(\d+\.|-)\s+(.*)", t):
            tag = "ol" if m.group(1)[0].isdigit() else "ul"
            if in_list != tag:
                if in_list:
                    out.append(f"</{in_list}>")
                out.append(f"<{tag}>")
                in_list = tag
            out.append(f"<li>{inline(m.group(2))}</li>")
        else:
            out.append(f"<p>{inline(t)}</p>")
    if in_list:
        out.append(f"</{in_list}>")
    if in_table:
        out.append("</table>")
    return "\n".join(out)


def load(folder: Path, demo: bool):
    docs = []
    for md in sorted(folder.glob("*.md")):
        meta = json.loads(md.with_name(md.name + ".metadata.json").read_text(encoding="utf-8"))["metadataAttributes"]
        docs.append({**meta, "file": md.name, "demo": demo, "body": md_to_html(md.read_text(encoding="utf-8"))})
    return docs


def section(svc: str, name: str) -> str:
    docs = load(KB / svc / "policy", False) + load(KB / "demo_cases" / svc, True)
    docs.sort(key=lambda d: (d["demo"], TYPE_ORDER.index(d["docType"]), d["file"]))
    parts = [f'<section id="{svc}" class="svc"><h2>{name} 문서 {len(docs)}개</h2>']
    for d in docs:
        badge = TYPE_LABEL[d["docType"]] + (" · 시연 때 업로드" if d["demo"] else "")
        cls = "demo" if d["demo"] else d["docType"]
        parts.append(
            f'<details class="doc {cls}"><summary><span class="badge">{badge}</span>'
            f'{html.escape(d["title"])} <small>{d["file"]}</small></summary>{d["body"]}</details>'
        )
    return "\n".join(parts) + "</section>"


def main():
    facts = md_to_html((KB / "POLICY_FACTS.md").read_text(encoding="utf-8"))
    page = f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<title>모아홈쇼핑 RAG 챗봇 KB 문서</title>
<style>
body{{font-family:'Malgun Gothic',sans-serif;max-width:1100px;margin:0 auto;padding:24px;color:#222;background:#fafafa}}
nav a{{margin-right:16px;font-weight:bold;color:#0a58ca;text-decoration:none}}
img{{width:100%;border:1px solid #ddd;background:#fff}}
table{{border-collapse:collapse;margin:8px 0;background:#fff}} td{{border:1px solid #ccc;padding:4px 8px;font-size:14px}}
tr:first-child td{{background:#f0f0f0;font-weight:bold}}
details.doc{{background:#fff;border:1px solid #ddd;border-left:6px solid #888;margin:6px 0;padding:6px 12px}}
details.policy{{border-left-color:#1f6feb}} details.faq{{border-left-color:#2da44e}}
details.law{{border-left-color:#8250df}} details.demo{{border-left-color:#d4a72c;background:#fffbea}}
summary{{cursor:pointer;font-size:16px}} small{{color:#888}}
.badge{{display:inline-block;font-size:12px;padding:1px 6px;margin-right:8px;border-radius:4px;background:#eee}}
h2{{margin-top:40px;border-bottom:2px solid #333}}
</style>
<h1>모아홈쇼핑(가상) RAG 챗봇 KB 문서</h1>
<nav><a href="#arch">아키텍처</a><a href="#facts">고유 조건 요약</a><a href="#food">식품관</a><a href="#fashion">패션관</a></nav>
<section id="arch"><h2>아키텍처</h2><img src="architecture.png" alt="AWS 아키텍처 구성도"></section>
<section id="facts"><h2>고유 조건 요약 (POLICY_FACTS.md)</h2>{facts}</section>
{section("food", "식품관")}
{section("fashion", "패션관")}
<p><small>노란색 문서는 처음 동기화에서 빼고, 시연 때 Colab 버튼으로 올려 "근거 없음 → 답변 가능" 변화를 보여 준다.</small></p>
</html>"""
    OUT.write_text(page, encoding="utf-8")
    print(OUT)


if __name__ == "__main__":
    main()
