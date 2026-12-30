#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只改破音字，不動原檔其他內容。給「原本就有注音」的 .docx、.pptx、.html 用。

  python repair.py 檔案.docx                      # → 檔案_破音字修訂.docx ＋ 報告
  python repair.py 檔案.docx --set "12=1 30,41=0"  # 加上 AI／老師指定的讀音，從原檔重新產生
  python repair.py 檔案.docx --mark               # 不能自動改的字，在檔案裡加註解標出正確讀音
  python repair.py 檔案.docx --list                # 只看報告，不產生檔案

不需要安裝任何套件，也不需要連網或字型檔，能執行 Python 的 AI 都能用。
原檔不會被覆蓋。寫檔後會逐項比對，只要有讀音以外的差異就不輸出。

能改的注音：
  1. 注音字型（Bpmf…、ㄅ…、ToneOZ…）：只在字後加上看不見的讀音選擇符。
  2. 注音標示（Word 的「注音標示」、網頁的 <ruby>）：只換注音那幾個符號。
不能自動改的（舊式一個讀音一個字型檔、圖片、程式產生的文字）會列在報告，不會硬改；
Word、PowerPoint 可用 --mark 加註解標出來。
"""
import argparse
import html as htmlmod
import json
import os
import re
import sys
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fontnames  # noqa: E402
from zhuyin import DATA, Poyin, SKIP_TAGS, BLOCK_TAGS, VS_ALL, VS_BASE, TOKEN_RE, context, di_adverb, parse_sets, vs_char, split_units  # noqa: E402

IVS_FONT = re.compile(r"(?:ZY |Bpmf|ㄅ|字嗨注音|澳聲通|曉聲通|ToneOZ-(?:Zhuyin|YinPZ|Pinyin))", re.I)
OLD_FONT = re.compile(r"注音|破音|ChuIn|Zhuyin|Bopomofo", re.I)
SYLL = re.compile(r"^˙?[\u3105-\u3129]{1,3}[ˊˇˋˉ˙]?$")
READ_SPLIT = re.compile(r"\s+")


class Table:
    """讀音表：和注音字型的讀音編號相同，不必載入字型。"""

    def __init__(self):
        with open(os.path.join(DATA, "all_readings.json"), encoding="utf-8") as f:
            self.d = {c: v.split(" ") for c, v in json.load(f).items()}

    def readings(self, c):
        return self.d.get(c, [])

    def count(self, c):
        return max(1, len(self.readings(c)))

    def reading(self, c, j):
        r = self.readings(c)
        return r[j] if 0 <= j < len(r) else ""


def norm(z):
    z = re.sub(r"\s", "", htmlmod.unescape(z)).replace("ˉ", "").replace("一", "ㄧ").replace("丨", "ㄧ")
    return "˙" + z.replace("˙", "") if "˙" in z else z


def like(old, new):
    """照原本的寫法寫新讀音：輕聲點放前或放後、一聲有沒有標、前後空白都跟原本一樣。"""
    body = old.strip()
    if new.startswith("˙") and body.endswith("˙"):
        new = new[1:] + "˙"
    if "ˉ" in body and not re.search("[˙ˊˇˋ]", new):
        new += "ˉ"
    return old.replace(body, new, 1) if body else new


# ───────────── 讀檔：把文字拆成一個一個字，記住它在原始碼的位置 ─────────────

class Doc:
    """units：[{c, raw, vs, kind, part, a, b, …}]；edits：{part: [(起, 迄, 新字串)]}"""

    def __init__(self):
        self.src = {}
        self.units = []
        self.notes = []

    def add_text(self, part, start, text, kind, out, **info):
        p = start
        for c, raw, vs in split_units(text):
            u = {"c": c, "raw": raw, "vs": None, "cur": vs, "tok": 1, "kind": kind, "part": part, "a": p, "b": p + len(raw), **info}
            p += len(raw)
            if raw == c and len(c) == 1 and ord(c) in VS_ALL:
                if out and out[-1]["c"] != "\n":
                    out[-1]["kind"] = "split"      # 選擇符和字被拆在兩段，不碰
                continue
            out.append(u)

    def brk(self, out):
        out.append({"c": "\n", "tok": None})

    def pair_ruby(self, bases, rts):
        """bases：注音對應的字；rts：[(part, 起, 迄, 文字)]。"""
        rts = [r for r in rts if r[3].strip()]
        bases = [u for u in bases if len(u["c"]) == 1 and "\u3400" <= u["c"] <= "\u9fff"]
        if not bases or not rts:
            return
        parts = [(m.group(0), r, m.start()) for r in rts for m in re.finditer(r"\S+", r[3])]
        ok = len(parts) == len(bases) and all(SYLL.match(norm(p[0])) for p in parts)
        for i, u in enumerate(bases):
            if ok:
                t, r, off = parts[i]
                u.update(kind="ruby", rt=t, rp=r[0], ra=r[1] + off, rb=r[1] + off + len(t))
            else:
                u["kind"] = "ruby?"


def parse_html(doc, src, part=""):
    doc.src[part] = src
    kind = "ivs" if IVS_FONT.search(re.sub(r"base64,[A-Za-z0-9+/=]+", "", src)) else \
           "old" if OLD_FONT.search(" ".join(re.findall(r"font(?:-family)?\s*:[^;}\"]*", src))) else None
    out, pos, skip, ruby, in_rt, js = doc.units, 0, [], [], 0, 0
    for i, t in enumerate(TOKEN_RE.split(src)):
        if i % 2:
            m = re.match(r"<\s*(/)?\s*([a-zA-Z0-9]+)", t)
            if m:
                name, close = m.group(2).lower(), bool(m.group(1))
                if name in SKIP_TAGS and not t.rstrip().endswith("/>"):
                    if close and name in skip:
                        while skip.pop() != name:
                            pass
                    elif not close:
                        skip.append(name)
                elif name == "ruby":
                    if not close:
                        ruby.append({"base": [], "rt": []})
                    elif ruby:
                        r = ruby.pop()
                        doc.pair_ruby(r["base"], r["rt"])
                elif name in ("rt", "rp") and ruby:
                    r = ruby[-1]
                    if name == "rt" and not close and r["rt"]:
                        # 同一個 <ruby> 裡「字、注音、字、注音」交錯
                        if r["base"]:
                            doc.pair_ruby(r["base"][:r["n"]], r["rt"])
                            r["base"], r["rt"] = r["base"][r["n"]:], []
                    if name == "rt" and not close:
                        r["n"] = len(r["base"])
                    in_rt = 0 if close else (1 if name == "rt" else 2)
                elif name in BLOCK_TAGS:
                    doc.brk(out)
        elif t and skip:
            if skip[-1] == "script":
                js += sum("\u4e00" <= c <= "\u9fff" for c in t)
        elif t and in_rt:
            if in_rt == 1:
                ruby[-1]["rt"].append((part, pos, pos + len(t), t))
        elif t:
            n = len(out)
            doc.add_text(part, pos, t, kind, out)
            if ruby:
                ruby[-1]["base"].extend(out[n:])
        pos += len(t)
    if js:
        doc.notes.append(f"程式碼（script）裡有 {js} 個中文字，由程式產生的文字不在修訂範圍，請另外檢查。")


XML_TOK = re.compile(r"<[^>]+>|[^<]+")


def attrs(tag):
    return {k.split(":")[-1]: htmlmod.unescape(v) for k, v in re.findall(r"([\w:]+)\s*=\s*\"([^\"]*)\"", tag)}


class Fonts:
    """找出 Word 每段文字實際用的中文字型（本身設定 → 字元樣式 → 段落樣式 → 預設 → 佈景主題）。"""

    def __init__(self, files):
        g = lambda n: files.get(n, b"").decode("utf-8", "replace")
        th = next((g(n) for n in files if re.match(r"(word|ppt)/theme/theme1\.xml$", n)), "")
        self.theme = {}
        for k in ("major", "minor"):
            m = re.search(rf"<a:{k}Font>(.*?)</a:{k}Font>", th, re.S)
            b = m.group(1) if m else ""
            ea = re.search(r'<a:ea typeface="([^"]+)"', b) or re.search(r'<a:font script="Hant" typeface="([^"]+)"', b)
            self.theme[k] = ea.group(1) if ea else ""
        st = g("word/styles.xml")
        m = re.search(r"<w:rPrDefault>.*?</w:rPrDefault>", st, re.S)
        self.default = self.of(m.group(0) if m else "")
        self.styles, self.normal = {}, None
        for m in re.finditer(r"<w:style\b([^>]*)>(.*?)</w:style>", st, re.S):
            a, b = attrs(m.group(1)), m.group(2)
            base = re.search(r'<w:basedOn w:val="([^"]*)"', b)
            self.styles[a.get("styleId")] = (self.of(b), base.group(1) if base else None)
            if a.get("type") == "paragraph" and a.get("default") in ("1", "true"):
                self.normal = a.get("styleId")

    def of(self, xml):
        m = re.search(r"<w:rFonts\b[^>]*>", xml)
        a = attrs(m.group(0)) if m else {}
        t = a.get("eastAsiaTheme")
        ea = self.theme["major" if t.startswith("major") else "minor"] if t else a.get("eastAsia", "")
        latin = a.get("ascii") or a.get("hAnsi") or ""
        return pick_font(ea, latin) if font_kind(latin) else ea

    def style(self, sid):
        seen = set()
        while sid in self.styles and sid not in seen:
            seen.add(sid)
            f, sid = self.styles[sid]
            if f:
                return f
        return ""


def pick_font(ea, latin):
    """中文字型優先；只有英數字型欄位是注音字型時（有些軟體換字型只寫這一欄），也算注音字型。"""
    return latin if font_kind(latin or "") and not font_kind(ea or "") else ea or latin or ""


class SlideFonts:
    """投影片文字沒寫字型時，依「版面配置 → 母片 → 佈景主題」找標題和內文的字型。"""

    def __init__(self, files):
        self.files, self.cache = files, {}

    def rel(self, part, kind):
        x = self.files.get("%s/_rels/%s.rels" % tuple(part.rsplit("/", 1)), b"").decode("utf-8", "replace")
        for t in re.findall(r"<Relationship\b[^>]*>", x):
            a = attrs(t)
            if a.get("Type", "").endswith("/" + kind):
                return "ppt/" + re.sub(r"^(\.\./|/ppt/)", "", a.get("Target", ""))
        return ""

    def of(self, slide):
        """回傳 {"title": 字型, "body": 字型, "+mj": 字型, "+mn": 字型}"""
        mas = self.rel(self.rel(slide, "slideLayout"), "slideMaster") if slide in self.files else ""
        if mas in self.cache:
            return self.cache[mas]
        g = lambda n: self.files.get(n, b"").decode("utf-8", "replace")
        th, ms, out = g(self.rel(mas, "theme")) if mas else "", g(mas), {}
        for k, key in (("major", "+mj"), ("minor", "+mn")):
            m = re.search(rf"<a:{k}Font>(.*?)</a:{k}Font>", th, re.S)
            b = m.group(1) if m else ""
            f = lambda pat: (re.search(pat, b) or [None, ""])[1]
            out[key] = pick_font(f(r'<a:ea typeface="([^"]+)"') or f(r'<a:font script="Hant" typeface="([^"]+)"'), f(r'<a:latin typeface="([^"]+)"'))
        for tag, key, d in (("titleStyle", "title", "+mj"), ("bodyStyle", "body", "+mn"), ("otherStyle", "other", "+mn")):
            m = re.search(rf"<p:{tag}>(.*?)</p:{tag}>", ms, re.S)
            b = m.group(1) if m else ""
            f = lambda pat: (re.search(pat, b) or [None, ""])[1]
            v = pick_font(f(r'<a:ea typeface="([^"]+)"'), f(r'<a:latin typeface="([^"]+)"'))
            out[key] = out[d if not v else v[:3]] if not v or v.startswith("+") else v
        self.cache[mas] = out
        return out


def font_kind(name):
    name = name.lstrip("@")         # @ 開頭是直排用的同一套字型
    return "ivs" if IVS_FONT.match(name) else "old" if OLD_FONT.search(name) else None


def parse_office(doc, files, ext):
    fonts = Fonts(files)
    ns = "w" if ext == ".docx" else "a"
    pat = r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$" if ns == "w" else r"ppt/slides/slide\d+\.xml$"
    names = sorted((n for n in files if re.match(pat, n)), key=lambda n: (n != "word/document.xml", len(n), n))
    deck = SlideFonts(files)
    for part in names:
        src = files[part].decode("utf-8")
        doc.src[part] = src
        stack = []      # 段落可能巢狀（文字方塊在段落裡）
        runs = []
        ruby = None
        base = deck.of(part) if ns == "a" else {}
        role = "other"
        in_t = in_rt = False
        ttag = (0, 0)
        for m in XML_TOK.finditer(src):
            t = m.group(0)
            if t[0] != "<":
                if in_t and stack:
                    f, pr = runs[-1] if runs else ("", "")
                    if in_rt:
                        ruby["rt"].append((part, m.start(), m.end(), t))
                    else:
                        n = len(stack[-1]["u"])
                        doc.add_text(part, m.start(), t, font_kind(f), stack[-1]["u"],
                                     font=f, rpr=pr, deep=len(stack) > 1, ttag=ttag)
                        if ruby is not None:
                            ruby["base"].extend(stack[-1]["u"][n:])
                continue
            close, selfc = t[1] == "/", t.endswith("/>")
            name = re.match(r"</?([\w:]+)", t)
            name = name.group(1) if name else ""
            if name == ns + ":p" and not selfc:
                if close:
                    p = stack.pop()
                    doc.units.extend(p["u"])
                    doc.brk(doc.units)
                else:
                    stack.append({"u": [], "font": ""})
            elif name == ns + ":pStyle" and stack:
                stack[-1]["font"] = fonts.style(attrs(t).get("val"))
            elif name == ns + ":r" and not selfc:
                if close:
                    runs.pop()
                else:
                    end = src.find("</%s:r>" % ns, m.end())
                    pr = re.match(r"\s*<%s:rPr\b(?:[^>]*/>|.*?</%s:rPr>)" % (ns, ns), src[m.end():end], re.S)
                    pr = pr.group(0) if pr else ""
                    if ns == "w":
                        rs = re.search(r'<w:rStyle w:val="([^"]*)"', pr)
                        f = fonts.of(pr) or (fonts.style(rs.group(1)) if rs else "") or (stack[-1]["font"] if stack else "") \
                            or fonts.style(fonts.normal) or fonts.default
                    else:
                        ea, la = ((re.search(r'<a:%s typeface="([^"]*)"' % k, pr) or [None, ""])[1] for k in ("ea", "latin"))
                        ea, la = (base[x[:3]] if x[:3] in ("+mj", "+mn") else x for x in (ea, la))
                        f = pick_font(ea or base[role], la) if font_kind(la) or ea or not la else la
                    runs.append((f, pr))
            elif name == "p:sp":
                role = "other"
            elif name == "p:ph" and not close:
                role = "title" if attrs(t).get("type") in ("title", "ctrTitle") else "body"
            elif name == ns + ":t":
                in_t = not close and not selfc
                ttag = (m.start(), m.end())
            elif name == "w:br" and stack:
                doc.brk(stack[-1]["u"])
            elif name == "w:ruby":
                if close:
                    doc.pair_ruby(ruby["base"], ruby["rt"])
                    ruby = None
                else:
                    ruby = {"base": [], "rt": []}
            elif name == "w:rt" and ruby is not None:
                in_rt = not close


# ───────────── 判斷 ─────────────

def judge(doc, py, tb, fixes):
    us = doc.units
    # 只拿有注音的字判斷；先當作全部沒標，讓詞庫重新判一次
    work = [{"c": u["c"], "tok": u.get("tok"), "vs": None} for u in us]
    for u, w in zip(us, work):
        if u.get("cur") == -1:
            w["vs"] = -1
    py.auto(work)
    items = []
    for i, (u, w) in enumerate(zip(us, work)):
        c = u["c"]
        kind = u.get("kind")
        if not kind or len(c) != 1 or not py.is_poly(c) or tb.count(c) < 2 or u.get("cur") == -1:
            continue
        rs = tb.readings(c)
        if kind == "ivs":
            cur = u["cur"] or 0
            now = rs[cur] if cur < len(rs) else "第 %d 個讀音" % (cur + 1)
        elif kind == "ruby":
            now = norm(u["rt"])
            cur = rs.index(now) if now in rs else None
        else:
            # 舊式字型看不出目前唸哪個音：一般版當作第一個讀音；「破音」版要老師確認
            alt = bool(re.search(r"破音|Po\d", u.get("font", ""))) or kind != "old"
            cur, now = (None, "請確認") if alt else (0, "第一個讀音 " + rs[0])
        rule = w["vs"] if w.get("src") and w.get("src") != "本調" else None
        need = py.need_judge(c) and rule is None and not (c == "地" and not di_adverb(us, i))
        if rule is None and cur != 0 and kind in ("ivs", "ruby"):
            need = True      # 標了少用的讀音又沒有詞庫依據，要看上下文
        # 注音標示可以寫輕聲（看˙ㄧ看），和變調規則不同時尊重原稿
        if c in "一不" and now.startswith("˙"):
            rule = None
        items.append({"id": len(items) + 1, "i": i, "c": c, "kind": kind, "cur": cur, "now": now, "rs": rs,
                      "new": cur if rule is None else rule, "why": w.get("src", "") if rule is not None else "", "need": need})
        it = items[-1]
        # 需要老師手動處理的：判斷的讀音和目前不同、要讀上下文，或目前讀音不明
        it["hand"] = kind not in ("ivs", "ruby") and (it["new"] != it["cur"] or need or cur is None)
    byid = {it["id"]: it for it in items}
    for k, j in fixes.items():
        if k not in byid:
            raise SystemExit(f"找不到 id {k}（共 {len(items)} 筆）")
        it = byid[k]
        if not 0 <= j < len(it["rs"]):
            raise SystemExit(f"id {k}「{it['c']}」只有 0～{len(it['rs']) - 1} 號讀音")
        it.update(new=j, why="指定", need=False)
        it["hand"] = it["kind"] not in ("ivs", "ruby") and j != it["cur"]
    return items


def make_edits(doc, items):
    ed = {}
    for it in items:
        if it["kind"] not in ("ivs", "ruby") or it["new"] is None or it["new"] == it["cur"]:
            continue
        u = doc.units[it["i"]]
        it["changed"] = True
        if it["kind"] == "ivs":
            ed.setdefault(u["part"], []).append((u["a"], u["b"], u["c"] + vs_char(it["new"])))
        else:
            ed.setdefault(u["rp"], []).append((u["ra"], u["rb"], like(u["rt"], it["rs"][it["new"]])))
    return ed


def apply(src, edits):
    for a, b, new in sorted(edits, reverse=True):
        src = src[:a] + new + src[b:]
    return src


VS_RE = re.compile("[%s-%s]|&#(?:x[eE]01[eE][0-9a-fA-F]|9179(?:8[4-9]|9[0-9]));" % (chr(VS_BASE), chr(VS_BASE + 15)))


def same_except_readings(old, new, edits):
    """拿掉讀音選擇符、遮住改過的注音後，前後必須一字不差。"""
    def mask(s, spans):
        for a, b in sorted(spans, reverse=True):
            s = s[:a] + "§" + s[b:]
        return VS_RE.sub("", s)
    shift, spans = 0, []
    for a, b, n in sorted(edits):
        if not re.fullmatch(r"[\u3105-\u3129ˊˇˋˉ˙]+", n) and VS_RE.sub("", n) != VS_RE.sub("", old[a:b]):
            return False
        spans.append((a + shift, a + shift + len(n)))
        shift += len(n) - (b - a)
    return mask(old, [(a, b) for a, b, _ in edits]) == mask(new, spans)


# ───────────── 報告 ─────────────

def report(path, name, doc, items):
    ctx = lambda it: context(doc.units, it["i"]).replace("|", "｜")
    opts = lambda it: "、".join(f"{j}={r}" for j, r in enumerate(it["rs"]))
    ch = [x for x in items if x.get("changed")]
    need = [x for x in items if x["need"] and x["kind"] in ("ivs", "ruby")]
    bad = [x for x in items if x["hand"]]
    L = [f"# 破音字修訂報告：{name}", "", f"破音字 {len(items)} 個，已改 {len(ch)} 個，需判斷 {len(need)} 個，不能自動改 {len(bad)} 個。", ""]
    L += [f"注意：{n}" for n in doc.notes] + ([""] if doc.notes else [])
    L += ["## 已改的字", "", "不該改的，用 --set \"id=原編號\" 改回來。", "", "| id | 上下文 | 原讀音 | 新讀音 | 依據 |", "|---|---|---|---|---|"]
    L += [f"| {x['id']} | {ctx(x)} | {x['now']} | {x['rs'][x['new']]} | {x['why']} |" for x in ch]
    L += ["", "## 需判斷（AI 要逐句讀上下文；目前讀音正確就不用動）", "", "| id | 上下文 | 目前讀音 | 可選讀音 |", "|---|---|---|---|"]
    L += [f"| {x['id']} | {ctx(x)} | {x['now']} | {opts(x)} |" for x in need]
    if bad:
        L += ["", "## 不能自動改（舊式注音字型或特殊排版，請在原檔手動處理）", "", "| id | 上下文 | 正確讀音 |", "|---|---|---|"]
        L += [f"| {x['id']} | {ctx(x)} | {x['rs'][x['new']] if x['new'] is not None else '需讀上下文：' + opts(x)} |" for x in bad]
    rest = [x for x in items if x not in ch and x not in need and x not in bad]
    L += ["", "## 沒有改的破音字（快速掃過，有錯再用 --set 改）", "", "| id | 上下文 | 目前讀音 | 可選讀音 |", "|---|---|---|---|"]
    L += [f"| {x['id']} | {ctx(x)} | {x['now']} | {opts(x)} |" for x in rest]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")
    return len(ch), len(need), len(bad)


def mark_docx(files, xml, base, doc, items):
    """在 word/document.xml 不能自動改的字加上 Word 註解；字的格式照抄，不影響排版。
    base 是同一份 xml 的讀音修改，一起套用。回傳 (新 xml, 標示數, 沒標到數)。"""
    part, W = "word/document.xml", "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    hand = [x for x in items if x["hand"]]
    todo = [(x, doc.units[x["i"]]) for x in hand]
    # 註解不能放在頁首頁尾、文字方塊、注音標示裡
    todo = [(x, u) for x, u in todo if u["part"] == part and not u.get("deep") and u["kind"] == "old"]
    if not todo:
        return apply(xml, base), 0, len(hand)
    cp = "word/comments.xml"
    com = files.get(cp, b"").decode("utf-8")
    n0 = max([int(i) for i in re.findall(r'<w:comment\b[^>]*w:id="(\d+)"', com)] + [-1]) + 1
    ed, notes, seen = [], [], set()
    for n, (x, u) in enumerate(todo, n0):
        text = f"「{x['c']}」應讀 {x['rs'][x['new']]}" if x["new"] is not None else f"「{x['c']}」請確認讀音：" + "、".join(x["rs"])
        r = "<w:r>" + u["rpr"].strip()
        t = '<w:t xml:space="preserve">'
        ed.append((u["a"], u["b"], f'</w:t></w:r><w:commentRangeStart w:id="{n}"/>{r}{t}{u["raw"]}</w:t></w:r><w:commentRangeEnd w:id="{n}"/>'
                   f'<w:r><w:commentReference w:id="{n}"/></w:r>{r}{t}'))
        if u["ttag"] not in seen:
            seen.add(u["ttag"])
            ed.append((*u["ttag"], t))
        notes.append(f'<w:comment w:id="{n}" w:author="注音字體小幫手" w:initials="注"><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:comment>')
    new = apply(xml, ed + base)
    body = lambda s: "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", s))
    if body(new) != body(apply(xml, base)):
        raise SystemExit("加註解後文字和原檔不同，已停止，沒有輸出檔案。")
    if com:
        files[cp] = com.replace("</w:comments>", "".join(notes) + "</w:comments>").encode("utf-8")
    else:
        files[cp] = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:comments xmlns:w="{W}">' + "".join(notes) + "</w:comments>").encode("utf-8")
        for fn, end, add in (("[Content_Types].xml", "</Types>", '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'),
                             ("word/_rels/document.xml.rels", "</Relationships>", '<Relationship Id="rIdZyComments" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>')):
            files[fn] = files[fn].decode("utf-8").replace(end, add + end).encode("utf-8")
    return new, len(todo), len(hand) - len(todo)


def mark_pptx(files, doc, items):
    """每張投影片加一則註解，列出不能自動改的字；投影片內容不動。回傳 (新增或更新的檔案, 標示數, 沒標到數)。"""
    hand, slides, add = [x for x in items if x["hand"]], {}, {}
    if any("moderncomment" in n.lower() for n in files):   # 新式註解和舊式註解不能混用
        return add, 0, len(hand)
    for x in hand:
        slides.setdefault(doc.units[x["i"]]["part"], []).append(x)
    P = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    CT = "application/vnd.openxmlformats-officedocument.presentationml."
    HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    get = lambda n: add.get(n, files.get(n, b"")).decode("utf-8")
    esc = lambda t: htmlmod.escape(t, quote=False)

    def ins(name, end, text):
        add[name] = get(name).replace(end, text + end).encode("utf-8")

    def rel(name, kind, target):
        if name not in files and name not in add:
            add[name] = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>').encode()
        ins(name, "</Relationships>", f'<Relationship Id="rIdZy{kind}" Type="{REL}{kind}" Target="{target}"/>')

    if not slides:
        return add, 0, 0
    au = "ppt/commentAuthors.xml"
    aid = max([int(i) for i in re.findall(r'<p:cmAuthor\b[^>]*\bid="(\d+)"', get(au))] + [-1]) + 1
    if au not in files:
        add[au] = (HEAD + f"<p:cmAuthorLst {P}></p:cmAuthorLst>").encode()
        ins("[Content_Types].xml", "</Types>", f'<Override PartName="/{au}" ContentType="{CT}commentAuthors+xml"/>')
        rel("ppt/_rels/presentation.xml.rels", "commentAuthors", "commentAuthors.xml")
    ins(au, "</p:cmAuthorLst>", f'<p:cmAuthor id="{aid}" name="注音字體小幫手" initials="注" lastIdx="{len(slides)}" clrIdx="{aid}"/>')
    for n, (part, xs) in enumerate(slides.items(), 1):
        rows = [f"{context(doc.units, x['i'], 5)}　" + (f"應讀 {x['rs'][x['new']]}" if x["new"] is not None else "請確認：" + "、".join(x["rs"])) for x in xs]
        cm = (f'<p:cm authorId="{aid}" dt="2026-01-01T00:00:00.000" idx="{n}"><p:pos x="10" y="10"/>'
              f'<p:text>{esc("要手動改的破音字：" + chr(10) + chr(10).join(rows))}</p:text></p:cm>')
        rn = "ppt/slides/_rels/" + os.path.basename(part) + ".rels"
        old = re.search(r'Target="(?:\.\./|/ppt/)(comments/[^"]+)"', get(rn))
        if old:
            ins("ppt/" + old.group(1), "</p:cmLst>", cm)
        else:
            cn = "ppt/comments/commentZy%d.xml" % n
            add[cn] = (HEAD + f"<p:cmLst {P}>{cm}</p:cmLst>").encode("utf-8")
            ins("[Content_Types].xml", "</Types>", f'<Override PartName="/{cn}" ContentType="{CT}comments+xml"/>')
            rel(rn, "comments", "../comments/commentZy%d.xml" % n)
    return add, len(hand), 0


def main():
    ap = argparse.ArgumentParser(description="只改破音字，不動原檔其他內容")
    ap.add_argument("input")
    ap.add_argument("-o", "--output")
    ap.add_argument("--set", action="append", help="id=讀音編號，例如 \"12=1 30,41=0\"")
    ap.add_argument("--list", action="store_true", help="只產生報告")
    ap.add_argument("--mark", action="store_true", help="（Word、PowerPoint）不能自動改的字，加註解標出正確讀音")
    ap.add_argument("--no-sandhi", action="store_true", help="不檢查「一」「不」的變調")
    ap.add_argument("--font-name", action="append", help="（Word、PowerPoint）把同一套注音字型的名稱都改成這個，例如 \"ㄅ字嗨注音標楷 Regular\"；"
                    "沒指定時，自動改成這台電腦裝的那一版")
    ap.add_argument("--keep-font-names", action="store_true", help="不改字型名稱")
    a = ap.parse_args()
    ext = os.path.splitext(a.input)[1].lower()
    if ext not in (".docx", ".pptx", ".html", ".htm"):
        raise SystemExit("只支援 .docx、.pptx、.html。.doc／.ppt 請先另存成新格式；PDF、圖片請用 overlay.py。")
    out = a.output or "%s_破音字修訂%s" % os.path.splitext(a.input)
    if os.path.abspath(out) == os.path.abspath(a.input):
        raise SystemExit("輸出檔名和原檔相同，為了保留原檔，請換一個檔名。")
    doc = Doc()
    if ext in (".docx", ".pptx"):
        zin = zipfile.ZipFile(a.input)
        infos = zin.infolist()
        files = {i.filename: zin.read(i) for i in infos}
        parse_office(doc, files, ext)
    else:
        with open(a.input, "rb") as f:
            rawb = f.read()
        for enc in ("utf-8", "cp950", "utf-16"):
            try:
                src = rawb.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise SystemExit("無法辨識檔案編碼，請另存成 UTF-8。")
        parse_html(doc, src)
    tb = Table()
    py = Poyin(not a.no_sandhi, tb)
    items = judge(doc, py, tb, parse_sets(a.set))
    plain = {}      # 認不出是注音字型的字，列出字型名稱，方便找原因
    for u in doc.units:
        if ext in (".docx", ".pptx") and not u.get("kind") and "\u4e00" <= u["c"][0] <= "\u9fff":
            plain[u.get("font") or "（沒有指定）"] = plain.get(u.get("font") or "（沒有指定）", 0) + 1
    if plain:
        doc.notes.append("這些字型的字看不出有注音，沒有檢查：" + "、".join(f"{k}（{v} 字）" for k, v in sorted(plain.items(), key=lambda x: -x[1])[:6]))
    fit = lambda fs: fontnames.fit_office(fs, a.font_name) if ext in (".docx", ".pptx") and not a.keep_font_names else ({}, {}, [])
    _, renamed, missing = fit(files if ext in (".docx", ".pptx") else {})
    if renamed:
        doc.notes.append(("字型名稱已依 --font-name 改名：" if a.font_name else "字型名稱和這台電腦裝的版本不同，Word／PowerPoint 會對不到而改用別的字型，已改名：") +
                         "、".join(f"{k} → {v}" for k, v in renamed.items()) + "（只改名稱，字型本身一樣）")
    if missing:
        doc.notes.append("這台電腦沒有安裝：" + "、".join(missing) + "。在老師的電腦上執行才能檢查名稱；"
                         "老師電腦的版本名稱不同時，用 --font-name 指定（名稱對照見 references/fonts.md）")
    alt_new = fontnames.add_alt_names(files) if ext == ".docx" and not a.keep_font_names else {}
    if alt_new:
        doc.notes.append("Word 字型表補上另一版字型的備用名稱，對方電腦只裝 Google 版或 GitHub 版都能顯示注音")
    if not items and not renamed and not alt_new:
        raise SystemExit("\n".join(doc.notes) + "\n沒有找到帶注音的破音字。原檔若還沒有注音，請改用 zhuyin.py 加注音；PDF、圖片請用 overlay.py。")
    edits = make_edits(doc, items) if items else {}
    new = {p: apply(doc.src[p], e) for p, e in edits.items()}
    for p in new:
        if not same_except_readings(doc.src[p], new[p], edits[p]):
            raise SystemExit(f"比對發現讀音以外的差異（{p}），已停止，沒有輸出檔案。")
    marked = None
    if a.mark and ext in (".docx", ".pptx") and not a.list:
        have = set(files)
        if ext == ".docx":
            d = "word/document.xml"
            x, k, left = mark_docx(files, doc.src[d], edits.get(d, []), doc, items)
            if k:
                new[d] = x
        else:
            add, k, left = mark_pptx(files, doc, items)
            files.update(add)
        for n in files:
            if n not in have:
                infos.append(zipfile.ZipInfo(n))
                infos[-1].compress_type = zipfile.ZIP_DEFLATED
        marked = (k, left)
    elif a.mark and not a.list:
        print("--mark 只支援 Word、PowerPoint；這個檔案請看報告。")
    if (renamed or alt_new) and not a.list:
        cur = {p: new[p].encode("utf-8") if p in new else b for p, b in files.items()}
        new.update(fit(cur)[0])
        cur.update({p: v.encode("utf-8") for p, v in new.items()})
        new.update(fontnames.add_alt_names(cur) if ext == ".docx" else {})
    d = os.path.join(os.path.dirname(out), "破音字檢查")      # 報告集中放在成品旁邊的資料夾
    os.makedirs(d, exist_ok=True)
    rep = os.path.join(d, os.path.splitext(os.path.basename(out))[0] + "_報告.md")
    n, need, bad = report(rep, os.path.basename(a.input), doc, items)
    if not a.list:
        if ext in (".docx", ".pptx"):
            with zipfile.ZipFile(out, "w") as zo:
                for i in infos:   # 沒改到的零件原封不動
                    zo.writestr(i, new[i.filename].encode("utf-8") if i.filename in new else files[i.filename], compress_type=i.compress_type)
        else:
            with open(out, "wb") as f:
                f.write(new.get("", src).encode(enc, "xmlcharrefreplace"))
        print(f"完成：{out}（已改 {n} 個讀音" + ("、字型名稱" if renamed or alt_new else "") + "，其餘內容比對後與原檔相同）")
        if marked:
            print(f"用註解標出 {marked[0]} 個要手動改的字" + (f"；另有 {marked[1]} 個所在位置不能加註解，請看報告" if marked[1] else ""))
    print(f"需 AI 判斷 {need} 個，不能自動改 {bad} 個 → {rep}")
    for x in doc.notes:
        print("注意：" + x)


if __name__ == "__main__":
    main()
