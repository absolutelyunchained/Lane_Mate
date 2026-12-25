"""lol_analiz.py ve lol_build.py ile aynı klasörde durmalı. Çalıştır: lol_app.pyw dosyasına çift tıkla"""
import base64
import json
import os
import re
import threading
import tkinter as tk
from tkinter import messagebox, ttk
from urllib.error import HTTPError
from urllib.request import urlopen

import lol_build
from lol_analiz import SUNUCULAR, analiz, getir
from lol_build import DD, canli_analiz, topla

# Veri dosyası kullanıcı klasöründe durur (yazma izni sorunu olmasın diye)
lol_build.DB = os.path.join(os.path.expanduser("~"), "lol_veri.db")

AYAR = os.path.join(os.path.expanduser("~"), "lol_ayar.json")
ARKA_UST, ARKA_ALT = (8, 16, 38), (34, 12, 48)
KART, YAZI, SOLUK, ALTIN = "#141c33", "#eef1f8", "#8d97b3", "#c8aa6e"
W, H = 900, 640
onbellek, resimler = {}, {}


def indir(url):
    if url not in onbellek:
        try:
            with urlopen(url, timeout=10) as r:
                onbellek[url] = base64.b64encode(r.read())
        except Exception:
            onbellek[url] = None
    return onbellek[url]


def oyun_bilgisi():
    surum = getir(f"{DD}/api/versions.json")[0]
    esya = getir(f"{DD}/cdn/{surum}/data/tr_TR/item.json")["data"]
    samp = getir(f"{DD}/cdn/{surum}/data/en_US/champion.json")["data"]
    vadi = sorted((k for k, v in esya.items() if v["maps"].get("11")), key=int, reverse=True)
    esya_url = {esya[k]["name"]: f"{DD}/cdn/{surum}/img/item/{k}.png" for k in vadi}
    samp_url = {}
    for k, v in samp.items():
        url = f"{DD}/cdn/{surum}/img/champion/{k}.png"
        samp_url[k.lower()] = samp_url[v["name"].lower()] = url
    return esya_url, samp_url


def resim(url, kucult):
    if not url or not onbellek.get(url):
        return None
    if (url, kucult) not in resimler:
        resimler[url, kucult] = tk.PhotoImage(data=onbellek[url]).subsample(kucult)
    return resimler[url, kucult]


class Uygulama(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LoL Yardımcım")
        self.geometry(f"{W}x{H}")
        self.resizable(True, True)
        self.dur = threading.Event()
        self.toplayici = None

        ust = tk.Frame(self, bg=KART, padx=10, pady=10)
        ust.pack(fill="x")
        self.key = self.kutu(ust, "API anahtarı", 18, show="*")
        self.ad = self.kutu(ust, "Ad#ETİKET", 16)
        self.sunucu = ttk.Combobox(ust, values=list(SUNUCULAR), width=5, state="readonly")
        self.sunucu.set("TR")
        self.sunucu.pack(side="left", padx=4)
        for yazi, komut in (("Profil", self.profil), ("Canlı maç", self.canli),
                            ("Veri topla", self.veri_topla), ("Durdur", self.dur.set)):
            tk.Button(ust, text=yazi, command=komut, bg=ALTIN, fg="#10131f",
                      relief="flat", padx=8).pack(side="left", padx=3)

        self.durum = tk.Label(self, bg=KART, fg=SOLUK, anchor="w", padx=10)
        self.durum.pack(side="bottom", fill="x")
        self.c = tk.Canvas(self, highlightthickness=0)
        self.c.pack(fill="both", expand=True)
        self.yuk = 0
        self.c.bind("<Configure>", lambda e: self.hizala())
        self.bind_all("<MouseWheel>", lambda e: self.c.yview_scroll(-e.delta // 120, "units"))
        try:
            with open(AYAR, encoding="utf-8") as f:
                ayar = json.load(f)
            self.key.insert(0, ayar.get("key", ""))
            self.ad.insert(0, ayar.get("ad", ""))
            self.sunucu.set(ayar.get("sunucu", "TR"))
        except (OSError, ValueError):
            pass
        self.temizle(600)
        self.yazi(W / 2, 250, "Riot ID'ni gir veya maçtayken 'Canlı maç'a bas", 16, anchor="center")

    def kutu(self, ust, etiket, en, **kw):
        tk.Label(ust, text=etiket, bg=KART, fg=SOLUK).pack(side="left")
        e = tk.Entry(ust, width=en, **kw)
        e.pack(side="left", padx=4)
        return e

    def hata(self, mesaj):
        self.durum.config(text="")
        messagebox.showerror("Hata", mesaj, parent=self)

    def temizle(self, yukseklik):
        self.yuk = yukseklik
        self.c.delete("all")
        for y in range(0, max(yukseklik, 2400), 6):
            o = min(y / 900, 1)
            renk = "#%02x%02x%02x" % tuple(int(a + (b - a) * o) for a, b in zip(ARKA_UST, ARKA_ALT))
            self.c.create_rectangle(-3000, y, W + 3000, y + 6, fill=renk, width=0)
        self.hizala()
        self.c.yview_moveto(0)

    def hizala(self):
        """İçeriği pencerenin ortasında tutar."""
        en, boy = self.c.winfo_width(), self.c.winfo_height()
        bosluk = max((en - W) // 2, 0)
        self.c.config(scrollregion=(-bosluk, 0, -bosluk + max(en, W), max(self.yuk, boy)))
        self.c.xview_moveto(0)

    def yazi(self, x, y, metin, boy=10, renk=YAZI, anchor="w"):
        self.c.create_text(x, y, text=metin, fill=renk, anchor=anchor, font=("Segoe UI", boy, "bold"))

    def kart(self, y, yuk, serit=ALTIN):
        self.c.create_rectangle(20, y, W - 20, y + yuk, fill=KART, width=0)
        self.c.create_rectangle(20, y, 26, y + yuk, fill=serit, width=0)

    def ikon(self, x, y, url, kucult):
        img = resim(url, kucult)
        if img:
            self.c.create_image(x, y, image=img, anchor="w")

    def arka(self, is_, ciz):
        self.durum.config(text="Yükleniyor...")

        def calis():
            try:
                sonuc = is_()
                self.after(0, lambda: (self.durum.config(text=""), ciz(*sonuc)))
            except HTTPError as e:
                m = {401: "API anahtarı geçersiz.", 403: "Anahtarın süresi dolmuş.",
                     404: "Bulunamadı.", 429: "Çok fazla istek, biraz bekle."}.get(e.code, str(e))
                self.after(0, self.hata, m)
            except Exception as e:
                self.after(0, self.hata, str(e))
        threading.Thread(target=calis, daemon=True).start()

    def profil(self):
        key, ad, sunucu = self.key.get().strip(), self.ad.get().strip(), self.sunucu.get()
        if not key or "#" not in ad:
            self.hata("API anahtarını ve Ad#ETİKET gir.")
            return

        def is_():
            ligler, maclar = analiz(key, ad, sunucu)
            esya, samp = oyun_bilgisi()
            for m in maclar:
                indir(samp.get(m["sampiyon"].lower()))
                for n in m["esya"].split(", "):
                    if n in esya:
                        indir(esya[n])
            return ligler, maclar, esya, samp
        self.arka(is_, self.profil_ciz)

    def kaydet(self):
        """Çalışan anahtarı ve ilk girilen Riot ID'yi (seninkini) saklar."""
        try:
            with open(AYAR, encoding="utf-8") as f:
                ayar = json.load(f)
        except (OSError, ValueError):
            ayar = {"ad": self.ad.get().strip(), "sunucu": self.sunucu.get()}
        ayar["key"] = self.key.get().strip()
        with open(AYAR, "w", encoding="utf-8") as f:
            json.dump(ayar, f)

    def profil_ciz(self, ligler, maclar, esya, samp):
        self.kaydet()
        self.temizle(150 + len(maclar) * 76)
        self.kart(15, 90)
        self.yazi(45, 40, self.ad.get(), 16, ALTIN)
        lig = "   |   ".join(f"{l['tier']} {l['rank']} {l['leaguePoints']} LP" for l in ligler)
        self.yazi(45, 68, lig or "Dereceli kaydı yok")
        if maclar:
            oran = 100 * sum(m["kazandi"] for m in maclar) / len(maclar)
            self.yazi(45, 90, f"Son {len(maclar)} maçta %{oran:.0f} kazanma", 10, SOLUK)
        for i, m in enumerate(maclar):
            y = 120 + i * 76
            renk = "#3b82f6" if m["kazandi"] else "#ef4444"
            self.kart(y, 68, renk)
            self.ikon(40, y + 34, samp.get(m["sampiyon"].lower()), 2)
            self.yazi(115, y + 22, m["sampiyon"], 11)
            self.yazi(115, y + 45, "Galibiyet" if m["kazandi"] else "Mağlubiyet", 9, renk)
            self.yazi(260, y + 22, f"{m['k']} / {m['d']} / {m['a']}", 12)
            self.yazi(260, y + 45, f"{m['csdk']:.1f} CS/dk", 9, SOLUK)
            idler = [n for n in m["esya"].split(", ") if n in esya]
            for j, n in enumerate(idler[:6]):
                self.ikon(400 + j * 70, y + 34, esya[n], 1)

    def canli(self):
        def is_():
            metin = canli_analiz()
            esya, samp = oyun_bilgisi()
            satirlar = []
            for s in metin.splitlines():
                e = re.match(r"\s+(.+?)\s+\((%\d+)\)$", s)
                satirlar.append((s, e.groups() if e else None))
                if e:
                    indir(esya.get(e.group(1)))
            bas = re.match(r"Sen: (.+?)\s+\|\s+Rakip: (.+)", satirlar[0][0])
            for ad in bas.groups():
                indir(samp.get(ad.lower()))
            return satirlar, bas.groups(), esya, samp
        self.arka(is_, self.canli_ciz)

    def canli_ciz(self, satirlar, eslesme, esya, samp):
        self.temizle(200 + len(satirlar) * 76)
        self.kart(15, 150)
        for x, ad in zip((150, 640), eslesme):
            self.ikon(x, 80, samp.get(ad.lower()), 1)
            self.yazi(x + 60, 152, ad, 12, anchor="center")
        self.yazi(W / 2, 80, "VS", 26, ALTIN, "center")
        y = 180
        for metin, e in satirlar[1:]:
            if e:
                self.kart(y, 70)
                self.ikon(40, y + 35, esya.get(e[0]), 1)
                self.yazi(125, y + 35, e[0], 12)
                self.yazi(W - 50, y + 35, e[1], 14, ALTIN, "e")
                y += 76
            elif metin.strip():
                self.yazi(30, y + 12, metin.strip(), 11)
                y += 30

    def veri_topla(self):
        if self.toplayici and self.toplayici.is_alive():
            return
        self.dur.clear()
        key, sunucu = self.key.get().strip(), self.sunucu.get()
        if not key:
            self.hata("Önce API anahtarını gir.")
            return
        self.durum.config(text="Veri toplanıyor, ilk maçlar birazdan gelir...")
        yaz = lambda m: self.after(0, lambda: self.durum.config(text=m))

        def calis():
            try:
                topla(key, sunucu, yaz, self.dur)
                yaz("Toplama durdu.")
            except Exception as e:
                self.after(0, self.hata, f"Veri toplama hatası: {e}")
        self.toplayici = threading.Thread(target=calis, daemon=True)
        self.toplayici.start()


if __name__ == "__main__":
    Uygulama().mainloop()
