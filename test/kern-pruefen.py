#!/usr/bin/env python3
"""Prüft den Rechenkern aus index.html ohne Browser: jsc (macOS) baut und liest GIFs, ffmpeg liest gegen.

Aufruf: python3 test/kern-pruefen.py VIDEO_ODER_GIF ...
Je Datei und Einstellung: Das GIF muss sich mit ffmpeg fehlerfrei lesen lassen, und der eigene Leser muss
Pixel für Pixel dasselbe sehen wie ffmpeg. Dazu Größe, Bildfehler (PSNR) und die Größe, die ffmpeg selbst schafft.
"""
import base64, json, math, os, re, subprocess, sys, tempfile

HIER = os.path.dirname(os.path.abspath(__file__))
JSC = "/System/Library/Frameworks/JavaScriptCore.framework/Versions/Current/Helpers/jsc"
FF = "/opt/homebrew/bin/ffmpeg"
kern = re.search(r'<script id="kern" type="text/plain">(.*?)</script>', open(os.path.join(HIER, "..", "index.html")).read(), re.S).group(1)
JS = r"""
const A = JSON.parse(readFile(DIR + "/auftrag.json")), roh = readFile(DIR + "/roh", "binary"), S = A.sw * A.sh * 4;
const hole = k => ({ w: A.sw, h: A.sh, d: roh.subarray(k * S, k * S + S) });
const B = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
function b64(u) { const t = []; for (let i = 0; i < u.length; i += 3) { const v = u[i] << 16 | (u[i + 1] || 0) << 8 | (u[i + 2] || 0);
  t.push(B[v >> 18] + B[v >> 12 & 63] + (i + 1 < u.length ? B[v >> 6 & 63] : "=") + (i + 2 < u.length ? B[v & 63] : "=")); } return t.join(""); }
function fnv(d) { let h = 0x811c9dc5; for (let i = 0; i < d.length; i++) if (i % 4 < 3) h = Math.imul(h ^ d[i], 0x01000193) >>> 0; return h; }
(async () => {
  for (const o of A.laeufe) {
    const t = Date.now(), e = await gifBauen(o, hole, async () => false), ms = Date.now() - t, g = gifLesen(e.bytes, 1e9);
    let i = 0, rest = g.dauern[0], fehler = 0; // Bildfehler gegen das skalierte Original
    for (const p of o.plan) {
      while (rest <= 0) rest += g.dauern[++i];
      const z = skalieren(hole(p.key), o.ausschnitt, o.w, o.h, o.hart, false), d = g.bilder[i].d;
      for (let k = 0; k < z.length; k++) if (k % 4 < 3) fehler += (z[k] - d[k]) ** 2;
      rest -= p.cs;
    }
    print(JSON.stringify({ ms, n: e.anzahl, cs: g.dauern.reduce((a, b) => a + b, 0), psnr: 10 * Math.log10(65025 / (fehler / (o.plan.length * o.w * o.h * 3) || 1e-9)),
      hash: g.bilder.map(b => fnv(b.d)), gif: b64(e.bytes) }));
  }
})().catch(f => print("FEHLER " + f + f.stack));
"""

def fnv(d):
    h = 0x811c9dc5
    for x in d: h = ((h ^ x) * 0x01000193) & 0xffffffff
    return h

ok = True
for datei in sys.argv[1:]:
    with tempfile.TemporaryDirectory() as d:
        sw = 240
        subprocess.run([FF, "-v", "error", "-t", "5", "-i", datei, "-vf", f"fps=10,scale={sw}:{sw}:force_original_aspect_ratio=increase,crop={sw}:{sw}",
                        "-pix_fmt", "rgba", "-f", "rawvideo", d + "/roh"], check=True)
        n = os.path.getsize(d + "/roh") // (sw * sw * 4)
        basis = dict(plan=[dict(key=i, cs=10) for i in range(n)], ausschnitt=dict(x=0, y=0, w=1, h=1), w=120, h=120, farben=32,
                     qualitaet=100, raster=0, hart=False, alpha=False)
        laeufe = [dict(basis, **x) for x in ({}, dict(qualitaet=85), dict(qualitaet=70), dict(qualitaet=50), dict(qualitaet=0), dict(farben=256, w=240, h=240), dict(farben=4),
                                             dict(raster=1), dict(raster=2), dict(hart=True, w=77, h=53), dict(w=1, h=1))]
        json.dump(dict(sw=sw, sh=sw, laeufe=laeufe), open(d + "/auftrag.json", "w"))
        open(d + "/lauf.js", "w").write(f"const DIR = {json.dumps(d)};\n" + kern.replace('"use strict";', "", 1) + JS)
        r = subprocess.run([JSC, d + "/lauf.js"], capture_output=True, text=True)
        zeilen = [z for z in r.stdout.splitlines() if z.startswith("{")]
        print(f"\n{os.path.basename(datei)}: {n} Bilder")
        if len(zeilen) != len(laeufe): print("jsc:", r.stdout[-600:], r.stderr[-600:]); ok = False
        for o, z in zip(laeufe, zeilen):
            e = json.loads(z); gif = base64.b64decode(e["gif"]); open(d + "/x.gif", "wb").write(gif)
            f = subprocess.run([FF, "-v", "error", "-i", d + "/x.gif", "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], capture_output=True)
            k = o["w"] * o["h"] * 3
            gleich = [fnv(f.stdout[i:i + k]) for i in range(0, len(f.stdout), k)] == e["hash"]
            gut = gleich and not f.stderr and e["cs"] == n * 10
            ok &= gut
            subprocess.run([FF, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{sw}x{sw}", "-r", "10", "-i", d + "/roh", "-filter_complex",
                            f"scale={o['w']}:{o['h']}:flags=area,split[a][b];[a]palettegen=max_colors={o['farben']}[p];[b][p]paletteuse=dither=none:diff_mode=rectangle", d + "/ff.gif"], check=True)
            print(f"  {'ok    ' if gut else 'FEHLER'} {o['w']:3}x{o['h']:<3} {o['farben']:3} Farben  Qualität {o['qualitaet']:3}  Raster {o['raster']}  {len(gif)/1000:7.1f} KB"
                  f"  (ffmpeg {os.path.getsize(d + '/ff.gif')/1000:7.1f})  PSNR {e['psnr']:5.1f}  {e['ms']} ms  {f.stderr.decode()[:120]}")
sys.exit(0 if ok else 1)
