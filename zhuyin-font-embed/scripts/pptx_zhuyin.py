# -*- coding: utf-8 -*-
"""PowerPoint 加注音：由 `python zhuyin.py pptx 簡報.pptx` 呼叫。

只改投影片裡的文字和字型；動畫、圖片、版面設定都保留。注音字比較寬，放不下的文字方塊用
PowerPoint 自己的「文字縮小以符合」（normAutofit），表格則縮小字級。字型以未壓縮 EOT 內嵌。
"""
import os
import re
import struct
import zipfile

import zhuyin as z

A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
EMU = 12700.0
AFTER_EA = ("cs", "sym", "hlinkClick", "hlinkMouseOver", "rtl", "extLst")
MIN_SCALE = 0.3


def a(t):
    return "{%s}%s" % (A, t)


def p(t):
    return "{%s}%s" % (P, t)


def eot(ttf, family):
    """未壓縮的 EOT 0x00020001（PowerPoint 的 .fntdata 格式）。"""
    from fontTools.ttLib import TTFont
    import io
    f = TTFont(io.BytesIO(ttf), lazy=True)
    o, pan = f["OS/2"], f["OS/2"].panose
    names = [family, "Regular", str(f["name"].getDebugName(5) or ""), family]
    body = struct.pack("<10B", *(getattr(pan, k) for k in ("bFamilyType", "bSerifStyle", "bWeight", "bProportion", "bContrast",
                                                          "bStrokeVariation", "bArmStyle", "bLetterForm", "bMidline", "bXHeight")))
    body += struct.pack("<BBIHH", 1, 0, o.usWeightClass, o.fsType, 0x504C)
    body += struct.pack("<6I", o.ulUnicodeRange1, o.ulUnicodeRange2, o.ulUnicodeRange3, o.ulUnicodeRange4,
                        getattr(o, "ulCodePageRange1", 0), getattr(o, "ulCodePageRange2", 0))
    body += struct.pack("<5I", f["head"].checkSumAdjustment, 0, 0, 0, 0)
    for n in names:
        b = n.encode("utf-16-le")
        body += struct.pack("<HH", 0, len(b)) + b
    body += struct.pack("<HH", 0, 0)
    return struct.pack("<4I", 16 + len(body) + len(ttf), len(ttf), 0x00020001, 0) + body + ttf


def resolve(base, target):
    return os.path.normpath(os.path.join(os.path.dirname(base), target)).replace("\\", "/") if not target.startswith("/") else target[1:]


class Deck:
    """查文字方塊實際的大小和字級（投影片 → 版面配置 → 母片 → 簡報預設）。"""

    def __init__(self, files, parse):
        self.files, self.parse, self.cache = files, parse, {}
        pres = self.tree("ppt/presentation.xml")
        s = pres.find(p("sldSz"))
        self.w, self.h = int(s.get("cx")) / EMU, int(s.get("cy")) / EMU
        self.default = pres.find(p("defaultTextStyle"))

    def tree(self, n):
        if n not in self.cache:
            self.cache[n] = self.parse(self.files[n])
        return self.cache[n]

    def rel(self, part, kind):
        r = "%s/_rels/%s.rels" % (os.path.dirname(part), os.path.basename(part))
        if r in self.files:
            for e in self.tree(r):
                if e.get("Type", "").endswith("/" + kind):
                    return resolve(part, e.get("Target"))
        return None

    def chain(self, part, sp):
        """同一個版面配置區在版面配置、母片裡對應的方塊，加上母片文字樣式。"""
        out, styles = [sp], []
        ph = sp.find("./%s/%s/%s" % (p("nvSpPr"), p("nvPr"), p("ph")))
        lay = self.rel(part, "slideLayout")
        mas = self.rel(lay, "slideMaster") if lay else None
        if ph is not None:
            ty, ix = ph.get("type", "body"), ph.get("idx")
            alt = {"ctrTitle": "title", "subTitle": "body", "obj": "body"}
            for n in (lay, mas):
                best = None
                for s in (self.tree(n).iter(p("sp")) if n else ()):
                    q = s.find("./%s/%s/%s" % (p("nvSpPr"), p("nvPr"), p("ph")))
                    if q is None:
                        continue
                    t = q.get("type", "body")
                    if n == lay and ix is not None and q.get("idx") == ix:
                        best = s
                        break
                    if best is None and (t == ty or alt.get(t, t) == alt.get(ty, ty)):
                        best = s
                if best is not None:
                    out.append(best)
            kind = "titleStyle" if ty in ("title", "ctrTitle") else "bodyStyle" if ty in ("body", "subTitle", "obj") else "otherStyle"
        else:
            kind = "otherStyle"
        if mas:
            st = self.tree(mas).find("./%s/%s" % (p("txStyles"), p(kind)))
            if st is not None:
                styles.append(st)
        if self.default is not None:
            styles.append(self.default)
        return out, styles

    def size(self, chain, sp):
        for s in chain:
            x = s.find("./%s/%s" % (p("spPr"), a("xfrm")))
            if x is not None and x.find(a("ext")) is not None:
                off, e = x.find(a("off")), x.find(a("ext"))
                w, h, left = int(e.get("cx")) / EMU, int(e.get("cy")) / EMU, int(off.get("x")) / EMU
                g = sp.getparent()
                while g is not None:         # 群組會縮放裡面的方塊
                    gx = g.find("./%s/%s" % (p("grpSpPr"), a("xfrm")))
                    if g.tag == p("grpSp") and gx is not None and gx.find(a("chExt")) is not None:
                        c, d = gx.find(a("chExt")), gx.find(a("ext"))
                        kx, ky = (int(d.get(k)) / max(1, int(c.get(k))) for k in ("cx", "cy"))
                        left = int(gx.find(a("off")).get("x")) / EMU + (left - int(gx.find(a("chOff")).get("x")) / EMU) * kx
                        w, h = w * kx, h * ky
                    g = g.getparent()
                return w, h, left
        return None


def pick(chain, get, default):
    for s in chain:
        v = get(s)
        if v is not None:
            return v
    return default


def ppr_lookup(par, lsts, styles):
    """回傳函式：依段落層級，由近到遠找某個段落屬性。"""
    pp = par.find(a("pPr"))
    lv = int(pp.get("lvl", 0)) + 1 if pp is not None else 1
    levels = [pp] if pp is not None else []
    for l in lsts + styles:
        if l is not None:
            e = l.find(a("lvl%dpPr" % lv))
            if e is not None:
                levels.append(e)
    return levels


def par_info(par, lsts, styles):
    lv = ppr_lookup(par, lsts, styles)

    def dsz(e):
        d = e.find(a("defRPr"))
        return float(d.get("sz")) / 100 if d is not None and d.get("sz") else None

    def spc(tag):
        def g(e):
            x = e.find(a(tag))
            if x is None or not len(x):
                return None
            return (x[0].tag == a("spcPct"), float(x[0].get("val").rstrip("%")) / (1 if x[0].get("val").endswith("%") else 1000) / 100
                    if x[0].tag == a("spcPct") else float(x[0].get("val")) / 100)
        return pick(lv, g, None)
    size = pick(lv, dsz, 18.0)
    mar = pick(lv, lambda e: int(e.get("marL")) / EMU if e.get("marL") else None, 0)
    return size, mar, spc("lnSpc"), spc("spcBef"), spc("spcAft")


class Fit:
    def __init__(self, zf):
        t = zf.tt
        self.cmap, self.hm, self.upm = zf.cmap, t["hmtx"], t["head"].unitsPerEm
        self.line = max(1.2, (t["hhea"].ascent - t["hhea"].descent + t["hhea"].lineGap) / self.upm)

    def width(self, c, zy):
        o = ord(c)
        if 0xE0100 <= o <= 0xE01EF:
            return 0
        if zy and o in self.cmap:
            return self.hm[self.cmap[o]][0] / self.upm
        return 1.0 if o > 0x2E80 else 0.3 if c in " .,:;'!|il" else 0.56

    def height(self, pars, w, k, zy, wrap=True):
        """pars：[(預設字級, 縮排, 行距, 段前, 段後, [(字, 字級)])]；回傳 (總高, 最寬的一行)。"""
        total, widest = 0, 0
        for size, mar, ln, bef, aft, chars in pars:
            avail = max(10, w - mar)
            big = max([s for _, s in chars] or [size]) * k
            x, lines, word = 0, 1, 0
            for c, s in chars:
                if c == "\n":
                    widest, x, word, lines = max(widest, x), 0, 0, lines + 1
                    continue
                d = self.width(c, zy) * s * k
                latin = ord(c) < 0x2E80 and c != " "
                word = word + d if latin else 0
                if wrap and x + d > avail and x > 0:
                    lines += 1
                    x = min(word, avail) if latin else 0
                    if not latin or x < d:
                        x = d
                else:
                    x += d
                widest = max(widest, x)
            lh = big * (self.line if zy else 1.2)
            lh = lh * ln[1] if ln and ln[0] else ln[1] if ln else lh
            for s in (bef, aft):
                if s:
                    total += s[1] * big if s[0] else s[1]
            total += lines * lh
        return total, widest


def runs_of(par):
    return [r for r in par if r.tag in (a("r"), a("fld"), a("br"))]


def par_text(par, size):
    out = []
    for r in runs_of(par):
        if r.tag == a("br"):
            out.append(("\n", size))
            continue
        pr, t = r.find(a("rPr")), r.find(a("t"))
        s = float(pr.get("sz")) / 100 if pr is not None and pr.get("sz") else size
        out += [(c, s) for c in (t.text or "" if t is not None else "")]
    return out


def set_font(r, fam, etree):
    pr = r.find(a("rPr"))
    if pr is None:
        pr = etree.Element(a("rPr"))
        r.insert(0, pr)
    for t in ("latin", "ea", "cs"):
        for e in pr.findall(a(t)):
            pr.remove(e)
    pos = next((i for i, e in enumerate(pr) if etree.QName(e).localname in AFTER_EA), len(pr))
    for t in ("cs", "ea", "latin"):
        e = etree.Element(a(t))
        e.set("typeface", fam)
        pr.insert(pos, e)


def solve(need, cap):
    """由大到小找放得下的縮放比例。"""
    k = cap
    while k > MIN_SCALE and not need(k):
        k -= 0.025
    return max(k, MIN_SCALE)


def scale_runs(tx, pars, k):
    for par, info in zip(tx.findall(a("p")), pars):
        for r in runs_of(par):
            rp = r.find(a("rPr"))
            if r.tag == a("r") and rp is not None:
                s = float(rp.get("sz")) / 100 if rp.get("sz") else info[0]
                rp.set("sz", str(int(s * k * 2) * 50))


def shrink_shape(deck, fit, part, sp, etree):
    tx = sp.find(p("txBody"))
    chain, styles = deck.chain(part, sp)
    box = deck.size(chain, sp)
    if box is None:
        return None
    w, h, left = box
    bodies = [s.find("./%s/%s" % (p("txBody"), a("bodyPr"))) for s in chain]
    bodies = [b for b in bodies if b is not None]

    def g(k, d):
        return pick(bodies, lambda b: b.get(k), d)
    ins = [int(g(k, d)) / EMU for k, d in (("lIns", 91440), ("rIns", 91440), ("tIns", 45720), ("bIns", 45720))]
    wrap = g("wrap", "square") != "none"
    if g("vert", "horz") != "horz":
        w, h = h, w
        ins = ins[2:] + ins[:2]
    cols = int(g("numCol", 1))
    lsts = [s.find("./%s/%s" % (p("txBody"), a("lstStyle"))) for s in chain]
    pars = []
    for par in tx.findall(a("p")):
        info = par_info(par, lsts, styles)
        pars.append((*info, par_text(par, info[0])))
    own = tx.find(a("bodyPr"))
    na = own.find(a("normAutofit"))
    k0 = float(na.get("fontScale", "100000").rstrip("%")) / (100 if "%" in na.get("fontScale", "") else 100000) if na is not None else 1.0
    iw, ih = (w - ins[0] - ins[1]) / cols, (h - ins[2] - ins[3]) * cols
    if wrap:
        limit = max(ih, fit.height(pars, iw, k0, False)[0]) * 1.01
        k = solve(lambda s: fit.height(pars, iw, s, True)[0] <= limit, k0)
        if len(pars) == 1 and fit.height(pars, iw, k0, False, False)[1] <= iw:   # 原本只有一行的標題，稍微縮小就能維持一行
            one = solve(lambda s: fit.height(pars, iw, s, True, False)[1] <= iw * 0.98, k)
            if k0 * 0.8 <= one < k0 - 0.001:
                scale_runs(tx, pars, one / k0)
                return one / k0
    else:       # 不自動換行的方塊：不要超出投影片
        al = tx.find("./%s/%s" % (a("p"), a("pPr")))
        al = al.get("algn", "l") if al is not None else "l"
        mid = left + w / 2
        room = {"ctr": 2 * min(mid, deck.w - mid), "r": left + w}.get(al, deck.w - max(0, left)) - ins[0] - ins[1] - 4
        room = max(iw, room)
        k = solve(lambda s: fit.height(pars, iw, s, True, False)[1] <= room, k0)
        x = sp.find("./%s/%s" % (p("spPr"), a("xfrm")))
        new = min(fit.height(pars, iw, k, True, False)[1], room) + ins[0] + ins[1]
        if x is not None and sp.getparent().tag != p("grpSp") and new > w:      # 方塊跟著文字變寬
            move = (new - w) * {"ctr": 0.5, "r": 1}.get(al, 0)
            x.find(a("off")).set("x", str(int(max(0, left - move) * EMU)))
            x.find(a("ext")).set("cx", str(int(new * EMU)))
        if k < k0 - 0.001:      # 這種方塊不吃 fontScale，直接改字級
            scale_runs(tx, pars, k / k0)
        return k / k0
    if k < k0 - 0.001:
        for t in ("noAutofit", "normAutofit", "spAutoFit"):
            for e in own.findall(a(t)):
                own.remove(e)
        e = etree.Element(a("normAutofit"))
        e.set("fontScale", str(int(round(k * 100000))))
        own.insert(next((i + 1 for i, x in enumerate(own) if x.tag == a("prstTxWarp")), 0), e)
    return k / k0


def shrink_table(deck, fit, tbl, etree):
    cols = [int(c.get("w")) / EMU for c in tbl.find(a("tblGrid"))]
    worst = 1.0
    styles = [deck.default] if deck.default is not None else []
    for tr in tbl.findall(a("tr")):
        for i, tc in enumerate(tr.findall(a("tc"))):
            tx, pr = tc.find(a("txBody")), tc.find(a("tcPr"))
            if tx is None or tc.get("hMerge") or tc.get("vMerge"):
                continue
            g = lambda k, d: int(pr.get(k, d) if pr is not None else d) / EMU
            w = sum(cols[i:i + int(tc.get("gridSpan", 1))]) - g("marL", 91440) - g("marR", 91440)
            h = int(tr.get("h")) / EMU * int(tc.get("rowSpan", 1)) - g("marT", 45720) - g("marB", 45720)
            pars = []
            for par in tx.findall(a("p")):
                info = par_info(par, [tx.find(a("lstStyle"))], styles)
                pars.append((*info, par_text(par, info[0])))
            limit = max(h, fit.height(pars, w, 1, False)[0]) * 1.01
            k = solve(lambda s: fit.height(pars, w, s, True)[0] <= limit, 1.0)
            if k < 0.999:
                worst = min(worst, k)
                scale_runs(tx, pars, k)
    return worst


def build(inp, outp, key, font_file=None, fixes=None, sandhi=True, proof=False):
    from lxml import etree
    parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False, no_network=True)
    zf = z.ZhuyinFont(z.font_path(key, font_file, local=True))
    py, fam, fit = z.Poyin(sandhi, zf), zf.family, Fit(zf)
    with zipfile.ZipFile(inp) as zi:
        infos = zi.infolist()
        files = {i.filename: zi.read(i.filename) for i in infos}
    deck = Deck(files, lambda b: etree.fromstring(b, parser))
    slides = sorted((n for n in files if re.match(r"ppt/slides/slide\d+\.xml$", n)), key=lambda n: int(re.search(r"(\d+)\.xml", n).group(1)))
    # 依播放順序
    rel = {e.get("Id"): resolve("ppt/presentation.xml", e.get("Target")) for e in deck.tree("ppt/_rels/presentation.xml.rels")}
    ids = deck.tree("ppt/presentation.xml").find(p("sldIdLst"))
    order = [rel.get(e.get("{%s}id" % z.R_NS)) for e in ids] if ids is not None else []
    slides = [n for n in order if n in slides] + [n for n in slides if n not in order]
    units = []
    for n in slides:
        for par in deck.tree(n).iter(a("p")):
            us = []
            for r in runs_of(par):
                t = r.find(a("t"))
                if r.tag == a("br"):
                    us.append({"c": "\n", "tok": None})
                elif t is not None:
                    us += [{"c": c, "raw": raw, "vs": vs, "tok": t, "k": i, "pre": vs is not None} for i, (c, raw, vs) in enumerate(z.split_units(t.text or ""))]
            if us:
                py.auto(us)
                units += us + [{"c": "\n", "tok": None}]
    items = z.collect_items(units, zf, py)
    if fixes:
        byid = {it["id"]: it for it in items}
        for i, j in fixes.items():
            if i not in byid:
                raise SystemExit(f"找不到 id {i}（報告共 {len(items)} 筆）")
            units[byid[i]["u"]].update(vs=j, pre=True)
        items = z.collect_items(units, zf, py)
    by_t = {}
    for u in units:
        if u.get("tok") is not None:
            by_t.setdefault(id(u["tok"]), (u["tok"], []))[1].append(u)
    for t, us in by_t.values():
        t.text = "".join(u["c"] + z.vs_char(u.get("vs")) for u in us)
    small = {}
    for no, n in enumerate(slides, 1):
        root = deck.tree(n)
        fresh = set()       # 這次才換成注音字型的方塊；已經加過注音的不再縮小
        for r in root.iter(a("r")):
            t = r.find(a("t"))
            if t is None or not z.is_cjk(t.text or ""):
                continue
            ea = r.find("./%s/%s" % (a("rPr"), a("ea")))
            if ea is None or ea.get("typeface") != fam:
                box = next((x for x in r.iterancestors() if x.tag in (p("sp"), a("tbl"))), None)
                if box is not None:
                    fresh.add(box)
            set_font(r, fam, etree)
        for box in fresh:
            k = shrink_table(deck, fit, box, etree) if box.tag == a("tbl") else shrink_shape(deck, fit, n, box, etree)
            if k and k < 0.75:
                small[no] = min(small.get(no, 1), k)
        files[n] = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    # 內嵌整套字型
    with open(zf.path, "rb") as f:
        ttf = f.read()
    files["ppt/fonts/zhuyin1.fntdata"] = eot(ttf, fam)
    ct = deck.tree("[Content_Types].xml")
    if not any(e.get("Extension") == "fntdata" for e in ct.findall(z.q("Default", z.CT_NS))):
        d = etree.Element(z.q("Default", z.CT_NS))
        d.set("Extension", "fntdata")
        d.set("ContentType", "application/x-fontdata")
        ct.insert(0, d)
    rels = deck.tree("ppt/_rels/presentation.xml.rels")
    for e in list(rels):
        if e.get("Id") == "rIdZyFont1":
            rels.remove(e)
    e = etree.SubElement(rels, z.q("Relationship", z.PKG_R))
    e.set("Id", "rIdZyFont1")
    e.set("Type", z.FONT_REL)
    e.set("Target", "fonts/zhuyin1.fntdata")
    pres = deck.tree("ppt/presentation.xml")
    pres.set("embedTrueTypeFonts", "1")
    pres.set("saveSubsetFonts", "1")
    lst = pres.find(p("embeddedFontLst"))
    if lst is None:
        lst = etree.Element(p("embeddedFontLst"))
        after = [p(t) for t in ("sldMasterIdLst", "notesMasterIdLst", "handoutMasterIdLst", "sldIdLst", "sldSz", "notesSz", "smartTags")]
        pres.insert(max(i for i, x in enumerate(pres) if x.tag in after) + 1, lst)
    for x in list(lst):
        r = x.find(p("regular"))
        if r is not None and r.get("{%s}id" % z.R_NS) == "rIdZyFont1":
            lst.remove(x)
    x = etree.SubElement(lst, p("embeddedFont"))
    etree.SubElement(x, p("font")).set("typeface", fam)
    etree.SubElement(x, p("regular")).set("{%s}id" % z.R_NS, "rIdZyFont1")
    for n in ("[Content_Types].xml", "ppt/_rels/presentation.xml.rels", "ppt/presentation.xml"):
        files[n] = etree.tostring(deck.tree(n), xml_declaration=True, encoding="UTF-8", standalone=True)
    names = [i.filename for i in infos]
    with zipfile.ZipFile(outp, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in names + [n for n in files if n not in names]:
            zo.writestr(n, files[n])
    base = os.path.splitext(outp)[0]
    need = z.write_report(base, units, items, zf, 0)
    proof = z.want_proof(base, proof)
    if proof:
        z.docx_proof(base, units, items, zf, py, "".join(t.text for t, _ in by_t.values()))
    z.out(f"完成：{outp}（字型 {z.FONTS[key][1]}，內嵌 {len(ttf) // 1024} KB）")
    z.out(f"破音字 {len(items)} 個，需 AI 判斷 {len(need)} 個 → {z.check_path(base, '_破音字報告.md')}")
    if proof:
        z.out(f"校對頁：{z.check_path(base, '_破音字校對.html')}")
    if small:
        z.out("這些投影片的字縮得比較小，請看一下版面，字太多時建議分成兩張：" + "、".join(f"第 {i} 張（{k:.0%}）" for i, k in sorted(small.items())))
    if any(re.match(r"ppt/(diagrams/data|charts/chart)", n) for n in files):
        z.out("SmartArt 和圖表裡的文字沒有加注音。")
    if key in z.CREDIT:
        z.out(f"授權要求註明來源，請在最後一張投影片加一行：{z.CREDIT[key]}")
    z.out("提醒：注音字型已放進檔案，請用電腦版 PowerPoint 開啟；看不到注音時，在播放的電腦安裝這套字型。")
