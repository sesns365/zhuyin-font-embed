#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF、圖片 → 原位置換成注音字的網頁，可在瀏覽器修改，再列印或另存 PDF。

  python overlay.py 學習單.pdf                 # → 學習單_注音可修改.html、破音字報告
  python overlay.py 照片.jpg --font huninn
  python overlay.py 照片_注音可修改.html         # 圖片轉成的網頁 → 存成和原圖相同格式、大小的圖片
  python overlay.py 破音字檢查/學習單_注音工作檔 --font box  # 改過工作檔裡的「文字.json」後，重新產生

做法：把每頁原本的中文字去掉當底圖（圖片、表格、線條、英數都保留），再把注音字放回同一個位置。
有文字層的 PDF 直接取字；掃描 PDF 和圖片用文字辨識（OCR），辨識結果一定要由 AI 或老師對過原圖。

需要：pip install fonttools brotli pypdfium2 pillow；圖片和掃描檔另外需要 pip install rapidocr onnxruntime
"""
import argparse
import base64
import ctypes
import html as htmlmod
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zhuyin  # noqa: E402

HAN = re.compile(r"[\u3400-\u9fff]")
BPMF = re.compile(r"[\u3105-\u3129ˊˇˋ˙]")
CJK = re.compile(r"[\u3000-\u303f\u3105-\u3129\u3400-\u9fff\uff00-\uffef]")
IMG = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
SCALE = 200 / 72          # 底圖解析度 200 dpi


# ───────────── 有文字層的 PDF ─────────────

def pdf_page(page):
    """回傳 (去掉中文字的底圖, 文字段)。座標單位是 pt，原點在左上。"""
    import pypdfium2.raw as c
    H = page.get_height()
    tp = page.get_textpage()
    n = c.FPDFText_CountChars(tp)
    chars, objs = [], {}
    for i in range(n):
        u = c.FPDFText_GetUnicode(tp, i)
        ch = chr(u) if u else ""
        if not ch or 0xD800 <= u < 0xE000 or u in zhuyin.VS_ALL or ch in "\r\n\u0002":
            continue
        m = c.FS_MATRIX()
        c.FPDFText_GetMatrix(tp, i, m)
        if abs(m.b) > 0.01 * abs(m.a) or m.a <= 0:      # 旋轉的字留在底圖
            continue
        x, y = ctypes.c_double(), ctypes.c_double()
        c.FPDFText_GetCharOrigin(tp, i, x, y)
        box = c.FS_RECTF()
        c.FPDFText_GetLooseCharBox(tp, i, box)
        rgb = [ctypes.c_uint() for _ in range(4)]
        c.FPDFText_GetFillColor(tp, i, *rgb)
        ob = c.FPDFText_GetTextObject(tp, i)
        key = ctypes.cast(ob, ctypes.c_void_p).value if ob else None
        d = {"ch": ch, "x": x.value, "r": box.right, "base": H - y.value, "size": c.FPDFText_GetFontSize(tp, i) * m.d,
             "color": "#%02x%02x%02x" % tuple(v.value for v in rgb[:3]), "obj": key}
        chars.append(d)
        if key:
            objs.setdefault(key, [ob, ""])[1] += ch
    take = {k for k, (_, t) in objs.items() if CJK.search(t)}
    if not any(HAN.search(objs[k][1]) for k in take):
        return None, []
    han = sorted(d["size"] for d in chars if HAN.match(d["ch"]))
    mid = han[len(han) // 2]
    gone = 0
    for k in take:
        if c.FPDFPage_RemoveObject(page, objs[k][0]):
            c.FPDFPageObj_Destroy(objs[k][0])
            gone += 1
    if gone < len(take):
        print(f"注意：有 {len(take) - gone} 段文字無法從底圖去掉，可能會看到重疊，請檢查成品。")
    c.FPDFPage_GenerateContent(page)
    bg = page.render(scale=SCALE).to_pil().convert("RGB")
    segs, cur = [], None
    for d in chars:
        if d["obj"] not in take or (BPMF.match(d["ch"]) and d["size"] < mid * 0.62):   # 原本標在旁邊的小注音不要
            continue
        blank = not d["ch"].strip()
        if cur and not blank and abs(d["base"] - cur["base"]) < 0.25 * d["size"] and abs(d["size"] - cur["size"]) < 0.1 * d["size"] \
                and d["color"] == cur["color"] and -0.5 * d["size"] < d["x"] - cur["r"] < 0.9 * d["size"]:
            cur["text"] += " " * bool(cur.pop("sp", 0) and d["x"] - cur["r"] > 0.1 * d["size"]) + d["ch"]
            cur["r"] = max(cur["r"], d["r"])
        elif blank:
            if cur:
                cur["sp"] = 1
        else:
            cur = {"text": d["ch"], **{k: d[k] for k in ("x", "r", "base", "size", "color")}}
            segs.append(cur)
    for s in segs:
        s.pop("sp", None)
    return bg, segs


# ───────────── 圖片、掃描 PDF：文字辨識 ─────────────

_ocr = None


def ocr_page(img, k):
    """k：每個像素是幾 pt。"""
    global _ocr
    if _ocr is None:
        try:
            import logging
            from rapidocr import RapidOCR
        except ImportError:
            raise SystemExit("圖片和掃描檔需要文字辨識，請先執行：pip install rapidocr onnxruntime")
        _ocr = RapidOCR()
        logging.disable(logging.INFO)
    import numpy as np
    from PIL import Image
    res = _ocr(np.array(img)[:, :, ::-1])
    segs = []
    px = np.array(img).astype(int)
    for text, box in zip(res.txts or (), res.boxes if res.boxes is not None else ()):
        if not HAN.search(text):
            continue
        xs, ys = [p[0] for p in box], [p[1] for p in box]
        x0, x1, y0, y1 = max(0, int(min(xs))), int(max(xs)), max(0, int(min(ys))), int(max(ys))
        patch = px[y0:y1 + 1, x0:x1 + 1].reshape(-1, 3)
        if not len(patch):
            continue
        # 背景色取整塊最常見的顏色（取邊緣會誤取到表格框線）
        q = (patch // 16 * [256, 16, 1]).sum(1)
        bgc = np.median(patch[q == np.bincount(q).argmax()], axis=0)
        far = np.abs(patch - bgc).sum(1)
        ink = np.median(patch[far >= max(60, np.percentile(far, 97))], axis=0) if (far > 60).any() else np.zeros(3)
        # 蓋掉字，但保留貫穿整塊的長線（表格框線、底線）
        dark = np.abs(px[y0:y1 + 1, x0:x1 + 1] - bgc).sum(2) > 60
        keep = np.zeros_like(dark)
        pad = max(3, dark.shape[0] // 5)      # 線要延伸到字的外面才算框線，避免留下筆畫
        wide = np.abs(px[y0:y1 + 1, max(0, x0 - pad):x1 + 1 + pad] - bgc).sum(2) > 60
        keep[(wide.mean(1) > 0.9) | ((dark.mean(1) > 0.85) & (dark.shape[1] > 2.5 * dark.shape[0])), :] = True
        tall = np.abs(px[max(0, y0 - pad):y1 + 1 + pad, x0:x1 + 1] - bgc).sum(2) > 60
        keep[:, tall.mean(0) > 0.9] = True
        fill = Image.new("RGB", (dark.shape[1], dark.shape[0]), tuple(int(v) for v in bgc))
        img.paste(fill, (x0, y0), Image.fromarray(((~keep) * 255).astype("uint8")))
        h = y1 - y0
        segs.append({"text": text, "x": x0 * k, "r": x1 * k, "base": (y0 + y1) / 2 * k + 0.27 * h * k, "size": 0.72 * h * k,
                     "color": "#%02x%02x%02x" % tuple(int(v) for v in ink)})
    return segs


def room(bg, segs, wpt):
    """每段文字右邊還有多少空白可用（不碰到線條、圖片和下一段文字）。"""
    import numpy as np
    g = np.array(bg.convert("L")).astype(int)
    k = g.shape[1] / wpt
    right = max((s["r"] for s in segs), default=wpt)
    for s in segs:
        lim = max(right, s["r"])
        for o in segs:
            if o is not s and o["x"] > s["x"] + 1 and abs(o["base"] - s["base"]) < 0.8 * max(s["size"], o["size"]):
                lim = min(lim, max(s["r"], o["x"] - 1))
        y0, y1 = int((s["base"] - s["size"] * 0.85) * k), int((s["base"] + s["size"] * 0.1) * k)
        a, b = int(s["r"] * k), int(lim * k)
        band = g[max(0, y0):max(1, y1), a:b]
        if band.size:
            bad = np.nonzero(band.max(0) - band.min(0) > 40)[0]
            step = np.nonzero(np.abs(np.median(band, axis=0) - np.median(band[:, 0])) > 25)[0]
            stop = min([*bad[:1], *step[:1], band.shape[1]])
            lim = s["r"] + max(0, stop / k - 2 * bool(stop < band.shape[1]))
        if s["text"].rstrip().endswith(("（", "(")):      # 括號後面是作答的空格，多留一些
            lim = s["r"] + (lim - s["r"]) * 0.35
        s["max"] = max(lim, s["r"])


def prepare(path, work, force_ocr):
    from PIL import Image, ImageOps
    os.makedirs(work, exist_ok=True)
    pages, used = [], False

    def keep(bg, segs, w, h):
        room(bg, segs, w)
        name = "底圖%02d.jpg" % (len(pages) + 1)
        bg.save(os.path.join(work, name), quality=90)
        for s in segs:
            for f in ("x", "r", "base", "size", "max"):
                s[f] = round(s[f], 2)
        pages.append({"底圖": name, "寬": round(w, 2), "高": round(h, 2), "文字": segs})

    if path.lower().endswith(".pdf"):
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(path)
        for i in range(len(pdf)):
            p = pdf[i]
            w, h = p.get_size()
            bg, segs = (None, []) if force_ocr else pdf_page(p)
            if bg is None:
                bg = p.render(scale=SCALE).to_pil().convert("RGB")
                bg.save(os.path.join(work, "原圖%02d.png" % (i + 1)))
                segs, used = ocr_page(bg, w / bg.width), True
            keep(bg, segs, w, h)
    else:
        img = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        a4 = (595.28, 841.89) if img.height >= img.width else (841.89, 595.28)
        k = min(a4[0] / img.width, a4[1] / img.height)      # 放進 A4
        img.save(os.path.join(work, "原圖01.png"))
        segs, used = ocr_page(img, k), True
        keep(img, segs, img.width * k, img.height * k)
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        pages[0]["圖片格式"] = {"jpeg": "jpg", "png": "png", "webp": "webp"}.get(ext, "jpg" if ext == "jpg" else "png")
    with open(os.path.join(work, "文字.json"), "w", encoding="utf-8") as f:
        json.dump(pages, f, ensure_ascii=False, indent=1)
    return used


# ───────────── 產生網頁 ─────────────

EDITOR = r"""
(function(){
const R=%READ%,VS=0xE01E0,D=document;let cur=null,on=false,range=null;
const bar=D.createElement('div');bar.id='zy-bar';bar.className='no-bpmf';D.body.prepend(bar);
const pop=D.createElement('div');pop.id='zy-pop';D.body.append(pop);
function btn(t,f,h){const b=D.createElement('button');b.type='button';b.textContent=t;b.title=h||'';b.onmousedown=e=>e.preventDefault();b.onclick=f;bar.append(b);return b;}
const ed=btn('修改文字',()=>mode(!on),'開啟後可直接改字；點破音字可以換讀音');
function lab(t){const x=D.createElement('b');x.textContent=t;bar.append(x);}
lab('選取的這行');btn('放大',()=>size(1),'先點一段文字，再按放大');btn('縮小',()=>size(-1),'先點一段文字，再按縮小');
const num=D.createElement('input');num.type='number';num.min=4;num.max=200;num.step=1;num.title='字的大小，可以直接輸入數字';num.onchange=()=>{const v=parseFloat(num.value);if(v>=4&&v<=200&&need())fit(cur,v);show();};bar.append(num);
lab('全部的字');btn('放大',()=>all(1.05),'整份的字一起放大');btn('縮小',()=>all(1/1.05),'整份的字一起縮小');
lab('移動');btn('←',()=>move(-2,0),'選取的字往左移');btn('→',()=>move(2,0),'選取的字往右移');btn('↑',()=>move(0,-2),'選取的字往上移');btn('↓',()=>move(0,2),'選取的字往下移');
btn('新增文字',()=>{mode(true);const pg=[...D.querySelectorAll('.pg')].find(p=>p.getBoundingClientRect().bottom>150)||D.querySelector('.pg');
 const s=D.createElement('span');s.className='t';s.textContent='新文字';s.style.cssText='left:40pt;top:40pt;font-size:16pt';s.contentEditable='true';pg.append(s);pick(s);});
btn('刪除這段',()=>{if(cur){cur.remove();cur=null;}});
btn('列印／存成 PDF',()=>{mode(false);window.print();});
const FMT=(D.querySelector('meta[name="zhuyin-image"]')||{}).content;
if(FMT)btn('存成圖片（'+FMT.toUpperCase()+'）',picture,'存成和原圖一樣的格式和大小');
btn('另存修改後的網頁',save);
const tip=D.createElement('span');bar.append(tip);
function say(t){tip.textContent=t;}
function mode(v){on=v;D.body.classList.toggle('zy-edit',v);D.querySelectorAll('.t').forEach(s=>{if(v)s.contentEditable='true';else s.removeAttribute('contenteditable');});
 ed.textContent=v?'完成修改':'修改文字';if(!v)pick(null);pop.style.display='none';say(v?'點文字可以改字，點破音字會出現讀音選單。':'');}
function show(){num.value=cur?Math.round(parseFloat(cur.style.fontSize)*10)/10:'';}
function fit(s,v){const f=parseFloat(s.style.fontSize);s.style.top=(parseFloat(s.style.top)-(v-f)*0.7).toFixed(2)+'pt';s.style.fontSize=v.toFixed(2)+'pt';}
function all(k){D.querySelectorAll('.pg .t').forEach(s=>fit(s,parseFloat(s.style.fontSize)*k));show();}
function pick(s){D.querySelectorAll('.zy-cur').forEach(x=>x.classList.remove('zy-cur'));cur=s;if(s)s.classList.add('zy-cur');show();}
function need(){if(!cur)say('請先按「修改文字」，再點要調整的那一段。');return cur;}
function size(d){if(need()){fit(cur,Math.max(4,parseFloat(cur.style.fontSize)+d));show();}}
function move(x,y){if(need()){cur.style.left=(parseFloat(cur.style.left)+x)+'pt';cur.style.top=(parseFloat(cur.style.top)+y)+'pt';}}
function isVS(s,i){const c=s.codePointAt(i);return c>=VS&&c<VS+16;}
D.addEventListener('click',e=>{if(pop.contains(e.target)||bar.contains(e.target))return;pop.style.display='none';if(!on)return;
 const s=e.target.closest&&e.target.closest('.t');pick(s||null);if(!s)return;
 const w=D.createTreeWalker(s,NodeFilter.SHOW_TEXT);let n;
 while(n=w.nextNode()){const v=n.data;for(let i=0;i<v.length;){let c=String.fromCodePoint(v.codePointAt(i)),j=i+c.length;if(j<v.length&&isVS(v,j))j+=2;
  const r=D.createRange();r.setStart(n,i);r.setEnd(n,j);const b=r.getBoundingClientRect();
  if(R[c]&&e.clientX>=b.left&&e.clientX<=b.right&&e.clientY>=b.top&&e.clientY<=b.bottom){menu(n,i,j,c,b);return;}i=j;}}});
function menu(n,i,j,c,b){pop.innerHTML='';const now=j-i>c.length?n.data.codePointAt(i+c.length)-VS:0;
 R[c].split(' ').concat('不標注音').forEach((r,k,a)=>{const q=k===a.length-1?String.fromCodePoint(VS):k?String.fromCodePoint(VS+k):'';const x=D.createElement('button');x.type='button';
  const g=D.createElement('b');g.className='t2';g.textContent=c+q;const m=D.createElement('small');m.textContent=r;x.append(g,m);if(q?k===now:!now&&k===0&&j-i===c.length)x.className='on';
  x.onclick=()=>{n.data=n.data.slice(0,i)+c+q+n.data.slice(j);pop.style.display='none';};pop.append(x);});
 pop.style.display='block';pop.style.left=Math.max(4,Math.min(innerWidth-pop.offsetWidth-8,b.left))+'px';pop.style.top=Math.min(innerHeight-pop.offsetHeight-8,b.bottom+6)+'px';}
D.addEventListener('paste',e=>{if(on){e.preventDefault();D.execCommand('insertText',false,e.clipboardData.getData('text/plain').replace(/\s*\n\s*/g,' '));}});
D.addEventListener('keydown',e=>{if(on&&e.key==='Enter')e.preventDefault();});
async function picture(){mode(false);await D.fonts.ready;const pg=D.querySelector('.pg'),im=pg.querySelector('img'),c=D.createElement('canvas');
 c.width=im.naturalWidth;c.height=im.naturalHeight;const x=c.getContext('2d'),o=pg.getBoundingClientRect(),k=c.width/o.width;
 x.fillStyle='#fff';x.fillRect(0,0,c.width,c.height);x.drawImage(im,0,0,c.width,c.height);x.textBaseline='alphabetic';
 pg.querySelectorAll('.t').forEach(s=>{const y=getComputedStyle(s),b=s.getBoundingClientRect(),f=parseFloat(y.fontSize)*k;x.font=y.fontWeight+' '+f+'px '+y.fontFamily;x.fillStyle=y.color;
  const m=x.measureText('一'),u=m.fontBoundingBoxAscent,d=m.fontBoundingBoxDescent,L=s.textContent.split('\n'),h=b.height*k/L.length;
  L.forEach((t,i)=>x.fillText(t,(b.left-o.left)*k,(b.top-o.top)*k+h*i+(h-u-d)/2+u));});
 const z=D.getElementById('zy-credit'),cr=z&&getComputedStyle(z,'::after').content;if(cr&&cr!=='none'&&cr!=='normal'){x.font=11*k+'px sans-serif';x.fillStyle='#777';x.textAlign='center';x.fillText(cr.replace(/^"|"$/g,''),c.width/2,c.height-8*k);}
 const ty=FMT==='jpg'?'image/jpeg':'image/'+FMT;c.toBlob(b=>{const a=D.createElement('a');a.href=URL.createObjectURL(b);a.download=(D.title||'注音')+'.'+FMT;a.click();say('已下載圖片，大小和原圖一樣。');},ty,0.95);}
function save(){mode(false);const c=D.documentElement.cloneNode(true);c.querySelectorAll('#zy-bar,#zy-pop').forEach(x=>x.remove());
 const a=D.createElement('a');a.href=URL.createObjectURL(new Blob(['<!doctype html>\n'+c.outerHTML],{type:'text/html'}));a.download=(D.title||'注音')+'_修改後.html';a.click();say('已下載修改後的網頁。');}
})();
"""

PAGE_CSS = """
@page{size:%Wpt %Hpt;margin:0}
html{-webkit-print-color-adjust:exact;print-color-adjust:exact}
body{margin:0;background:#ddd}
.pg{position:relative;margin:12px auto;background:#fff;overflow:hidden;break-after:page;break-inside:avoid}
.pg:last-of-type{break-after:auto}
.pg img{position:absolute;left:0;top:0;width:100%;height:100%}
.t{position:absolute;white-space:pre;line-height:1.4;font-weight:400}
.zy-edit .t{outline:1px dashed #6a9;cursor:text}.zy-edit .t.zy-cur{outline:2px solid #e66;background:rgba(255,250,200,.6)}
#zy-bar{position:sticky;top:0;z-index:99;background:#264;padding:8px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;color:#fff;font:15px sans-serif}
#zy-bar button{font:15px sans-serif;padding:6px 10px;border:0;border-radius:6px;background:#fff;color:#264;cursor:pointer}
#zy-bar b{font-weight:400;margin-left:10px}#zy-bar input{font:15px sans-serif;width:58px;padding:5px;border:0;border-radius:6px}
#zy-pop{position:fixed;display:none;z-index:100;background:#fff;border:2px solid #264;border-radius:8px;padding:6px;box-shadow:0 4px 14px rgba(0,0,0,.3)}
#zy-pop button{margin:3px;padding:4px 8px;border:1px solid #bbb;border-radius:6px;background:#fff;cursor:pointer}
#zy-pop button.on{border-color:#e66;background:#fee}
#zy-pop b{font-size:30px;font-weight:400;line-height:1.4}#zy-pop small{display:block;font:13px sans-serif}
@media print{body{background:none}.pg{margin:0}#zy-bar,#zy-pop{display:none!important}}
"""


def build(work, out, key):
    with open(os.path.join(work, "文字.json"), encoding="utf-8") as f:
        pages = json.load(f)
    zf = zhuyin.ZhuyinFont(zhuyin.font_path(key))
    upm = zf.tt["head"].unitsPerEm
    up, down = zf.tt["hhea"].ascent / upm, -zf.tt["hhea"].descent / upm
    hm = zf.tt["hmtx"]
    han = hm[zf.cmap[ord("一")]][0] / upm

    def width(t):
        return sum(hm[zf.cmap[ord(c)]][0] / upm if ord(c) in zf.cmap else (han if ord(c) > 0x2E80 else 0.6) for c in t)

    body, small = [], 0
    for p in pages:
        with open(os.path.join(work, p["底圖"]), "rb") as f:
            b = base64.b64encode(f.read()).decode()
        L = [f'<div class="pg" style="width:{p["寬"]}pt;height:{p["高"]}pt"><img alt="" src="data:image/jpeg;base64,{b}">']
        ss = [s for s in p["文字"] if s["text"].strip()]
        for s in ss:
            s["fs"] = min(s["size"], (s["max"] - s["x"]) / width(s["text"].strip()))
        # 同一段落的各行用一樣的字級
        ss.sort(key=lambda s: s["base"])
        para = []
        for s in ss:
            for g in para:
                o = g[-1]
                if abs(o["size"] - s["size"]) < 0.12 * o["size"] and o["color"] == s["color"] and abs(o["x"] - s["x"]) < 2.5 * s["size"] \
                        and 0.8 * s["size"] < s["base"] - o["base"] < 1.75 * s["size"]:
                    g.append(s)
                    break
            else:
                para.append([s])
        for g in para:
            low = min(s["fs"] for s in g)
            for s in g:
                s["fs"] = low
        for s in ss:
            t, fs = s["text"].strip(), s["fs"]
            small += fs < s["size"] * 0.95
            # 讓基線和原本的字對齊：行高 1.4 時，基線在行框內的位置
            top = s["base"] - ((1.4 - up - down) / 2 + up) * fs
            L.append(f'<span class="t" style="left:{s["x"]:.2f}pt;top:{top:.2f}pt;font-size:{fs:.2f}pt;color:{s["color"]}">{htmlmod.escape(t)}</span>')
        body.append("\n".join(L) + "\n</div>")
    with open(os.path.join(zhuyin.DATA, "all_readings.json"), encoding="utf-8") as f:
        allr = json.load(f)
    text = "".join(s["text"] for p in pages for s in p["文字"])
    want = set(zhuyin.common_chars()) | set(text)
    js = EDITOR.replace("%READ%", json.dumps({c: r for c, r in allr.items() if " " in r and c in want}, ensure_ascii=False))
    js = re.sub(r"[^\x00-\x7f]", lambda m: "\\u%04x" % ord(m.group(0)) if ord(m.group(0)) < 0x10000 else m.group(0), js)
    css = PAGE_CSS.replace("%W", str(pages[0]["寬"])).replace("%H", str(pages[0]["高"]))
    title = os.path.splitext(os.path.basename(out))[0]
    src = (f'<!doctype html>\n<html lang="zh-Hant"><head><meta charset="utf-8"><title>{htmlmod.escape(title)}</title>\n'
           f'<meta name="zhuyin-extra" content="common">\n' + (f'<meta name="zhuyin-image" content="{pages[0]["圖片格式"]}">\n' if pages[0].get("圖片格式") else "") + f'<style>{css}</style></head><body>\n' + "\n".join(body) + f"\n<script>{js}</script>\n</body></html>")
    zhuyin.build_html(src, out, key, toggle=False, only=".t,.t2")
    none = sorted({c for c in text if HAN.match(c) and c not in allr})
    if none:
        print("這些字沒有注音，可能是辨識錯誤、簡體字或罕用字，請確認：" + "、".join(none))
    if small:
        print(f"有 {small} 段因為注音字比較寬，字級縮小以放進原位置；可在網頁按「修改文字」調整大小。")


def to_image(path):
    """把（修改後的）網頁存成和原圖相同格式、相同大小的圖片。"""
    import tempfile
    import pypdfium2 as pdfium
    from PIL import Image
    src = zhuyin.read_text(path)
    m = re.search(r'<meta name="zhuyin-image" content="(\w+)">', src)
    if not m:
        raise SystemExit("這個網頁不是由圖片轉成的，請用 zhuyin.py pdf 輸出 PDF。")
    size = Image.open(io.BytesIO(base64.b64decode(re.search(r'src="data:image/jpeg;base64,([^"]+)"', src).group(1)))).size
    with tempfile.TemporaryDirectory() as d:
        h = re.search(r"@page\{size:[\d.]+pt ([\d.]+)pt", src).group(1)      # 字型來源註記移進圖片底部
        with open(os.path.join(d, "a.html"), "w", encoding="utf-8") as f:
            f.write(src.replace("</body>", f"<style>#zy-credit{{position:absolute;left:0;right:0;top:calc({h}pt - 36px)}}</style></body>"))
        zhuyin.to_pdf(os.path.join(d, "a.html"), os.path.join(d, "a.pdf"), quiet=True)
        pdf = pdfium.PdfDocument(os.path.join(d, "a.pdf"))
        im = pdf[0].render(scale=size[0] / pdf[0].get_width()).to_pil().convert("RGB")
        pdf.close()
    out = os.path.splitext(path)[0] + "." + m.group(1)
    if im.size != size:
        im = im.resize(size, Image.LANCZOS)
    im.save(out, quality=95)
    print(f"完成：{out}（{size[0]}×{size[1]}）")


def main():
    ap = argparse.ArgumentParser(description="PDF、圖片換成可修改的注音網頁")
    ap.add_argument("input", help="PDF、圖片、已產生的「…_注音工作檔」資料夾；給「…_注音可修改.html」則存成原圖格式的圖片")
    ap.add_argument("-o", "--output")
    ap.add_argument("--font", choices=zhuyin.FONTS.keys(), default="zihi", metavar="代號")
    ap.add_argument("--ocr", action="store_true", help="PDF 取出的文字是亂碼時，改用文字辨識")
    ap.add_argument("--pdf", action="store_true", help="同時輸出 PDF")
    a = ap.parse_args()
    if a.input.lower().endswith((".html", ".htm")):
        return to_image(a.input)
    if os.path.isdir(a.input):
        work = a.input.rstrip("/\\")
        base = re.sub("_注音工作檔$", "", work)
        if os.path.basename(os.path.dirname(os.path.abspath(work))) == zhuyin.CHECK_DIR:
            base = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(work))), os.path.basename(base))
    else:
        base, ext = os.path.splitext(a.input)
        if ext.lower() != ".pdf" and ext.lower() not in IMG:
            raise SystemExit("只支援 PDF 和圖片。Word、PowerPoint、網頁請用 repair.py 或 zhuyin.py。")
        work = zhuyin.check_path(os.path.splitext(a.output)[0] if a.output else base, "_注音工作檔")
        if prepare(a.input, work, a.ocr):
            print(f"文字是辨識出來的，請對照「{work}」裡的原圖檢查「文字.json」的 text，改好後執行：python overlay.py \"{work}\"")
    out = a.output or base + "_注音可修改.html"
    build(work, out, a.font)
    zhuyin.sync_pdf(out, a.pdf)


if __name__ == "__main__":
    main()
