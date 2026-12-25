import json
import threading
import tkinter as tk
from collections import Counter, defaultdict
from tkinter import ttk, messagebox
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

SUNUCULAR = {"TR": ("tr1", "europe"), "EUW": ("euw1", "europe"),
             "EUNE": ("eun1", "europe"), "NA": ("na1", "americas")}
MAC_SAYISI = 15


def getir(url, key=None):
    basliklar = {"User-Agent": "lol-analiz"}
    if key:
        basliklar["X-Riot-Token"] = key
    with urlopen(Request(url, headers=basliklar), timeout=15) as r:
        return json.load(r)


def esya_adlari():
    surum = getir("https://ddragon.leagueoflegends.com/api/versions.json")[0]
    veri = getir(f"https://ddragon.leagueoflegends.com/cdn/{surum}/data/tr_TR/item.json")
    return {int(k): v["name"] for k, v in veri["data"].items()}


def analiz(key, riot_id, sunucu):
    ad, etiket = riot_id.rsplit("#", 1)
    platform, bolge = SUNUCULAR[sunucu]
    pl = f"https://{platform}.api.riotgames.com"
    bl = f"https://{bolge}.api.riotgames.com"

    puuid = getir(f"{bl}/riot/account/v1/accounts/by-riot-id/{quote(ad.strip())}/{quote(etiket.strip())}", key)["puuid"]
    ligler = getir(f"{pl}/lol/league/v4/entries/by-puuid/{puuid}", key)
    idler = getir(f"{bl}/lol/match/v5/matches/by-puuid/{puuid}/ids?count={MAC_SAYISI}", key)
    esyalar = esya_adlari()

    maclar = []
    for mac_id in idler:
        bilgi = getir(f"{bl}/lol/match/v5/matches/{mac_id}", key)["info"]
        ben = next(p for p in bilgi["participants"] if p["puuid"] == puuid)
        dakika = max(bilgi["gameDuration"] / 60, 1)
        cs = ben["totalMinionsKilled"] + ben["neutralMinionsKilled"]
        maclar.append({
            "sampiyon": ben["championName"], "kazandi": ben["win"],
            "k": ben["kills"], "d": ben["deaths"], "a": ben["assists"],
            "csdk": cs / dakika,
            "esya": ", ".join(esyalar.get(ben[f"item{i}"], "") for i in range(6) if ben[f"item{i}"]),
        })
    return ligler, maclar


class Uygulama(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LoL Analiz")
        self.geometry("1000x600")

        ust = ttk.Frame(self, padding=10)
        ust.pack(fill="x")
        ttk.Label(ust, text="API anahtarı").pack(side="left")
        self.key = ttk.Entry(ust, width=28, show="*")
        self.key.pack(side="left", padx=5)
        ttk.Label(ust, text="Riot ID (Ad#ETİKET)").pack(side="left")
        self.ad = ttk.Entry(ust, width=22)
        self.ad.pack(side="left", padx=5)
        self.sunucu = ttk.Combobox(ust, values=list(SUNUCULAR), width=6, state="readonly")
        self.sunucu.set("TR")
        self.sunucu.pack(side="left", padx=5)
        self.buton = ttk.Button(ust, text="Analiz et", command=self.baslat)
        self.buton.pack(side="left")

        self.ozet = ttk.Label(self, padding=10, justify="left")
        self.ozet.pack(anchor="w")

        self.tablo = self.tablo_yap(("Şampiyon", "Sonuç", "K/D/A", "CS/dk", "Eşyalar"), (110, 70, 80, 60, 600), 15)
        self.sampiyonlar = self.tablo_yap(("Şampiyon", "Maç", "Kazanma %", "KDA"), (150, 60, 90, 60), 6)

    def tablo_yap(self, basliklar, genislikler, satir):
        t = ttk.Treeview(self, columns=basliklar, show="headings", height=satir)
        for b, g in zip(basliklar, genislikler):
            t.heading(b, text=b)
            t.column(b, width=g, stretch=b == "Eşyalar")
        t.pack(fill="both", expand=True, padx=10, pady=5)
        return t

    def baslat(self):
        key, riot_id, sunucu = self.key.get().strip(), self.ad.get().strip(), self.sunucu.get()
        if not key or "#" not in riot_id:
            messagebox.showwarning("Eksik", "API anahtarını ve Riot ID'yi (Ad#ETİKET) gir.")
            return
        self.buton.config(state="disabled")
        self.ozet.config(text="Yükleniyor...")

        def calis():
            try:
                sonuc = analiz(key, riot_id, sunucu)
                self.after(0, self.goster, *sonuc)
            except HTTPError as e:
                mesaj = {401: "API anahtarı geçersiz.", 403: "Anahtarın süresi dolmuş veya yetkisiz.",
                         404: "Oyuncu bulunamadı.", 429: "Çok fazla istek. 2 dakika bekle."}
                self.after(0, self.hata, mesaj.get(e.code, f"Riot hatası: {e.code}"))
            except Exception as e:
                self.after(0, self.hata, str(e))

        threading.Thread(target=calis, daemon=True).start()

    def hata(self, mesaj):
        self.buton.config(state="normal")
        self.ozet.config(text="")
        messagebox.showerror("Hata", mesaj)

    def goster(self, ligler, maclar):
        self.buton.config(state="normal")
        for t in (self.tablo, self.sampiyonlar):
            t.delete(*t.get_children())

        satirlar = [f'{l["queueType"].replace("RANKED_", "").replace("_", " ")}: {l["tier"]} {l["rank"]} '
                    f'{l["leaguePoints"]} LP  ({l["wins"]}G {l["losses"]}M)' for l in ligler] or ["Dereceli kaydı yok"]
        if maclar:
            gal = sum(m["kazandi"] for m in maclar)
            olum = sum(m["d"] for m in maclar) / len(maclar)
            satirlar.append(f"Son {len(maclar)} maç: %{100 * gal / len(maclar):.0f} kazanma, maç başı {olum:.1f} ölüm")
            if olum > 7:
                satirlar.append("İpucu: Ölüm sayın yüksek, görüş yokken ileri gitmemeye dikkat et.")
        self.ozet.config(text="\n".join(satirlar))

        gruplar = defaultdict(list)
        for m in maclar:
            gruplar[m["sampiyon"]].append(m)
            self.tablo.insert("", "end", values=(m["sampiyon"], "Galibiyet" if m["kazandi"] else "Mağlubiyet",
                              f'{m["k"]}/{m["d"]}/{m["a"]}', f'{m["csdk"]:.1f}', m["esya"]))

        for ad, _ in Counter(m["sampiyon"] for m in maclar).most_common():
            g = gruplar[ad]
            kda = sum(m["k"] + m["a"] for m in g) / max(sum(m["d"] for m in g), 1)
            self.sampiyonlar.insert("", "end", values=(ad, len(g), f'%{100 * sum(m["kazandi"] for m in g) / len(g):.0f}', f"{kda:.2f}"))


if __name__ == "__main__":
    Uygulama().mainloop()
