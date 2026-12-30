#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
注音字型在 Word／PowerPoint 裡的名稱對照，以及「這台電腦裝的是哪一版」。

同一套字型有不同版本，名稱不一樣：Google Fonts 版叫「ㄅ字嗨注音標楷」，
bpmfvs GitHub 版叫「ㄅ字嗨注音標楷 Regular」。檔案裡寫的名稱和電腦裝的不同時，
Word 找不到字型，會改用標楷體顯示，注音就不見了。

  python fontnames.py                 # 列出這台電腦裝了哪些注音字型、Word 裡的名稱
  python fontnames.py --all           # 列出所有已知名稱

只用 Python 內建功能，不必安裝套件。
"""
import os
import re
import struct
import sys

# 代號: [(英文名, 中文名), ...]。第一組是 zhuyin.py 下載的版本，後面是其他版本。
# 名稱是字型檔 name table 的 nameID 1（Windows Word 用這個名稱找字型），2026-12-30 逐檔讀出。
VARIANTS = {
    "zihi":       [("Bpmf Zihi Kai Std", "ㄅ字嗨注音標楷"), ("Bpmf Zihi KaiStd Regular", "ㄅ字嗨注音標楷 Regular")],
    "huninn":     [("Bpmf Huninn", "ㄅ注音粉圓"), ("Bpmf Huninn Regular", "ㄅ注音粉圓 Regular")],
    "iansui":     [("Bpmf Iansui", "ㄅ注音芫荽"), ("Bpmf Iansui Regular", "ㄅ注音芫荽 Regular")],
    "zihi-sans":  [("Bpmf Zihi Sans Regular", "ㄅ字嗨注音黑體 Regular")],
    "zihi-serif": [("Bpmf Zihi Serif Regular", "ㄅ字嗨注音宋體 Regular")],
    "gensen":     [("Bpmf GenSen Rounded R", "ㄅ源泉注音圓體 R")],
    "genseki":    [("Bpmf GenSeki Gothic R", "ㄅ源石注音黑體 R")],
    "genyog":     [("Bpmf GenYo Gothic R", "ㄅ源樣注音黑體 R")],
    "genyomin":   [("Bpmf GenYo Min R", "ㄅ源樣注音明體 R")],
    "genryu":     [("Bpmf GenRyu Min R", "ㄅ源流注音明體 R")],
    "genwan":     [("Bpmf GenWan Min R", "ㄅ源雲注音明體 R")],
    "box":        [("Bpmf Zihi Box R", "ㄅ字嗨注音加框 R")],
    "only":       [("Bpmf Zihi Only R", "ㄅ字嗨注音而已 R")],
    "toneoz":     [("ToneOZ-Zhuyin-Kai-Traditional", "ㄅ澳聲通注音庫楷-繁")],
    "toneoz-big": [("ToneOZ-ZhuyinW-Kai-Traditional", "ㄅ澳聲通大注音庫楷-繁")],
    "tsuipita":   [("ToneOZ-Zhuyin-Tsuipita-TC", "ㄅ曉聲通注音秋茄")],
    "tsuipita-pinyin": [("ToneOZ-YinPZ-Tsuipita-TC", "曉聲通雙拼秋茄-繁")],
}
# 不是 Word 找得到的名稱，但老師或 AI 常這樣打（少了 R／Regular、少了 ㄅ）：也認得是哪一套。
EXTRA = {
    "zihi": ["字嗨注音標楷", "Bpmf Zihi KaiStd"], "huninn": ["注音粉圓", "粉圓注音"], "iansui": ["注音芫荽", "芫荽注音"],
    "zihi-sans": ["Bpmf Zihi Sans", "ㄅ字嗨注音黑體"], "zihi-serif": ["Bpmf Zihi Serif", "ㄅ字嗨注音宋體"],
    "gensen": ["Bpmf GenSen Rounded", "ㄅ源泉注音圓體"], "genseki": ["Bpmf GenSeki Gothic", "ㄅ源石注音黑體"],
    "genyog": ["Bpmf GenYo Gothic", "ㄅ源樣注音黑體"], "genyomin": ["Bpmf GenYo Min", "ㄅ源樣注音明體"],
    "genryu": ["Bpmf GenRyu Min", "ㄅ源流注音明體"], "genwan": ["Bpmf GenWan Min", "ㄅ源雲注音明體"],
    "box": ["Bpmf Zihi Box", "ㄅ字嗨注音加框"], "only": ["Bpmf Zihi Only", "ㄅ字嗨注音而已"],
}
# 「芫荽」「粉圓」也有沒注音的一般版（名稱沒有 ㄅ／Bpmf），不能當成同一套。
NOT_ZHUYIN = {"芫荽", "粉圓", "iansui", "huninn", "jf open 粉圓"}


def norm(name):
    return re.sub(r"[\s_-]+", "", (name or "").lstrip("@").lower())


_INDEX = {}
for _k, _vs in VARIANTS.items():
    for _pair in _vs:
        for _n in _pair:
            _INDEX[norm(_n)] = _k
    for _n in EXTRA.get(_k, []):
        _INDEX[norm(_n)] = _k


def key_of(name):
    """字型名稱 → 代號（認不出回傳 None）。"""
    n = norm(name)
    if not n or n in {norm(x) for x in NOT_ZHUYIN}:
        return None
    return _INDEX.get(n)


def all_names(key):
    return [n for pair in VARIANTS.get(key, []) for n in pair]


# ───────────── 讀字型檔名稱（不需要 fontTools） ─────────────

def family_names(path):
    """回傳字型檔的 Windows 家族名稱（nameID 1，各語言），讀不到回傳 []。"""
    try:
        with open(path, "rb") as f:
            head = f.read(12)
            if head[:4] == b"ttcf":
                f.seek(12)
                off = struct.unpack(">I", f.read(4))[0]
                f.seek(off)
                head = f.read(12)
            n = struct.unpack(">H", head[4:6])[0]
            tables = f.read(16 * n)
            for i in range(n):
                tag, _, off, ln = struct.unpack(">4sIII", tables[16 * i:16 * i + 16])
                if tag == b"name":
                    f.seek(off)
                    data = f.read(ln)
                    break
            else:
                return []
        _, cnt, sto = struct.unpack(">3H", data[:6])
        out = []
        for i in range(cnt):
            pid, eid, lid, nid, l, o = struct.unpack(">6H", data[6 + 12 * i:18 + 12 * i])
            if pid == 3 and nid == 1:
                s = data[sto + o:sto + o + l].decode("utf-16-be", "replace")
                if s not in out:
                    out.append(s)
        return out
    except (OSError, struct.error, ValueError):
        return []


def _font_files():
    seen = set()
    if sys.platform == "win32":
        dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Fonts")]
        try:     # 登錄檔記的字型（檔名可能被改過）
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    k = winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
                except OSError:
                    continue
                i = 0
                while True:
                    try:
                        name, val, _ = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    if re.search(r"bpmf|toneoz|ㄅ|注音|聲通", name + val, re.I):
                        p = val if os.path.isabs(val) else os.path.join(dirs[0], val)
                        if p.lower() not in seen:
                            seen.add(p.lower())
                            yield p
        except ImportError:
            pass
    elif sys.platform == "darwin":
        dirs = [os.path.expanduser("~/Library/Fonts"), "/Library/Fonts"]
    else:
        dirs = [os.path.expanduser("~/.local/share/fonts"), os.path.expanduser("~/.fonts"), "/usr/share/fonts", "/usr/local/share/fonts"]
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for root, _, fs in os.walk(d):
            for f in fs:
                if re.match(r"(bpmf|toneoz)", f, re.I) and f.lower().endswith((".ttf", ".otf", ".ttc")):
                    p = os.path.join(root, f)
                    if p.lower() not in seen:
                        seen.add(p.lower())
                        yield p


_installed = None


def installed():
    """這台電腦裝的注音字型：{代號: {"names": [Word 裡的名稱…], "path": 檔案}}。"""
    global _installed
    if _installed is None:
        _installed = {}
        for p in _font_files():
            names = family_names(p)
            k = next((key_of(n) for n in names if key_of(n)), None)
            if k and any(n in all_names(k) for n in names):
                if k in _installed:      # 兩個版本都裝了：兩種名稱都找得到
                    _installed[k]["names"] += [n for n in names if n not in _installed[k]["names"]]
                else:
                    _installed[k] = {"names": names, "path": p}
    return _installed


def pick_same_script(name, names):
    """從 names 裡挑和 name 同一種寫法（中文或英文）的名稱。"""
    zh = bool(re.search(r"[\u3100-\u9fff]", name))
    return next((n for n in names if bool(re.search(r"[\u3100-\u9fff]", n)) == zh), names[0])


def target_name(name, forced=None):
    """name 這台電腦找不到、但裝了同一套的另一版時，回傳應改成的名稱；不必改回傳 None。
    forced：使用者指定的名稱（例如 "ㄅ字嗨注音標楷 Regular"），同一套的其他名稱都改成它。"""
    bare = name.lstrip("@")
    k = key_of(bare)
    if not k:
        return None
    if forced:
        for f in forced:
            if key_of(f) == k:
                return None if bare == f else name[:len(name) - len(bare)] + f
    inst = installed().get(k)
    if not inst or bare in inst["names"]:
        return None
    return name[:len(name) - len(bare)] + pick_same_script(bare, inst["names"])


FONT_TAG = re.compile(r"<(?:w:rFonts|w:font|a:latin|a:ea|a:cs|a:font|a:sym|p:font)\b[^>]*>")
FONT_ATTR = re.compile(r'((?:w:ascii|w:hAnsi|w:eastAsia|w:cs|w:name|typeface)=")([^"]+)(")')


def embedded_names(files):
    """檔案裡已內嵌的字型名稱：這些字型不能改名，否則對不到內嵌的字型。"""
    out = set()
    ft = files.get("word/fontTable.xml", b"").decode("utf-8", "replace")
    for m in re.finditer(r'<w:font\b[^>]*w:name="([^"]+)"[^>]*>(.*?)</w:font>', ft, re.S):
        if "<w:embed" in m.group(2):
            out.add(m.group(1))
    pr = files.get("ppt/presentation.xml", b"").decode("utf-8", "replace")
    for m in re.finditer(r"<p:embeddedFont>.*?</p:embeddedFont>", pr, re.S):
        t = re.search(r'typeface="([^"]+)"', m.group(0))
        if t:
            out.add(t.group(1))
    return out


def fit_office(files, forced=None):
    """把 Word／PowerPoint 裡這台電腦對不到的注音字型名稱，改成裝好的那一版。
    只改字型名稱屬性。回傳 ({零件: 新 xml}, {舊名: 新名}, [沒裝的字型名稱])。"""
    keep = embedded_names(files)
    new, done, missing = {}, {}, set()
    for part, data in files.items():
        if not part.endswith(".xml") or not re.match(r"(word|ppt)/", part):
            continue
        src = data.decode("utf-8", "replace")

        def tag(m):
            def att(a):
                name = a.group(2)
                if key_of(name) and name.lstrip("@") not in keep:
                    t = target_name(name, forced)
                    if t:
                        done[name] = t
                        return a.group(1) + t + a.group(3)
                    if not forced and key_of(name) not in installed():
                        missing.add(name.lstrip("@"))
                return a.group(0)
            return FONT_ATTR.sub(att, m.group(0))
        out = FONT_TAG.sub(tag, src)
        if out != src:
            new[part] = out
    return new, done, sorted(missing)


def other_version(name):
    """同一套字型另一個版本的中文名稱。只有一個版本的回傳 None。
    Windows Word 實測（2026-12-30）：字型表寫上這個備用名稱（w:altName），電腦只裝另一版也能顯示。"""
    bare = name.lstrip("@")
    k = key_of(bare)
    if not k or len(VARIANTS[k]) < 2:
        return None
    others = [n for pair in VARIANTS[k] if bare not in pair for n in pair]
    if not others:     # 少了 ㄅ／Regular 等不完整的名稱：用下載版以外的那一版
        others = [n for pair in VARIANTS[k][1:] for n in pair]
    return pick_same_script("ㄅ", others)     # 實測用的是中文名


def add_alt_names(files):
    """Word 字型表裡的注音字型，沒有備用名稱的補上另一版的名稱。回傳 {"word/fontTable.xml": 新 xml} 或 {}。"""
    ft = files.get("word/fontTable.xml")
    if not ft:
        return {}
    src = ft.decode("utf-8") if isinstance(ft, bytes) else ft

    def one(m):
        head, name, body = m.group(1), m.group(2), m.group(3)
        alt = other_version(name)
        if not alt or "<w:altName" in body:
            return m.group(0)
        return head + '<w:altName w:val="%s"/>' % alt + body + "</w:font>"
    out = re.sub(r'(<w:font\b[^>]*\bw:name="([^"]+)"[^>/]*>)(.*?)</w:font>', one, src, flags=re.S)
    return {"word/fontTable.xml": out} if out != src else {}


def main():
    if "--all" in sys.argv:
        for k, vs in VARIANTS.items():
            print(k + "：" + "／".join(f"{zh}（{en}）" for en, zh in vs))
        return
    inst = installed()
    if not inst:
        print("這台電腦沒有找到注音字型。")
        return
    for k, v in inst.items():
        other = [n for n in all_names(k) if n not in v["names"]]
        print(f"{k}：Word 名稱 " + "／".join(v["names"]) + f"（{v['path']}）" + (f"；另一版名稱 {'／'.join(other)} 在這台電腦會對不到" if other else ""))


if __name__ == "__main__":
    main()
