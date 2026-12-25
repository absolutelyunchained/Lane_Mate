"""lol_analiz.py ile aynı klasörde durmalı."""
import json
import sqlite3
import ssl
import threading
import time
import tkinter as tk
from collections import Counter
from tkinter import ttk
from urllib.error import HTTPError
from urllib.request import urlopen

from lol_analiz import SUNUCULAR, getir

DB = "lol_veri.db"
DD = "https://ddragon.leagueoflegends.com"
# Takımı belirgin şekilde iyileşen şampiyonlar (istersen listeye ekle)
IYILESEN = {"aatrox", "drmundo", "soraka", "sylas", "vladimir", "warwick", "yuumi",
            "swain", "briar", "nami", "sona", "fiddlesticks", "zac"}


def db_ac():
    db = sqlite3.connect(DB)
    db.execute("""CREATE TABLE IF NOT EXISTS kayit(mac TEXT, yama TEXT, sampiyon TEXT,
                  rakip TEXT, esyalar TEXT, kazandi INT)""")
    db.execute("CREATE INDEX IF NOT EXISTS i ON kayit(mac)")
    if "yol" not in [k[1] for k in db.execute("PRAGMA table_info(kayit)")]:
        db.execute("ALTER TABLE kayit ADD COLUMN yol TEXT")
    return db


def istek(url, key):
    while True:
        try:
            time.sleep(1.25)  # geliştirme anahtarı: 2 dakikada 100 istek
            return getir(url, key)
        except HTTPError as e:
            if e.code != 429:
                raise
            time.sleep(int(e.headers.get("Retry-After", 30)))


def topla(key, sunucu, yaz, dur):
    platform, bolge = SUNUCULAR[sunucu]
    pl = f"https://{platform}.api.riotgames.com"
    bl = f"https://{bolge}.api.riotgames.com"
    db = db_ac()
    lig = istek(f"{pl}/lol/league/v4/challengerleagues/by-queue/RANKED_SOLO_5x5", key)
    for oyuncu in lig["entries"]:
        ids = istek(f"{bl}/lol/match/v5/matches/by-puuid/{oyuncu['puuid']}/ids?queue=420&count=20", key)
        for mid in ids:
            if dur.is_set():
                return
            if db.execute("SELECT 1 FROM kayit WHERE mac=? AND yol IS NOT NULL", (mid,)).fetchone():
                continue
            info = istek(f"{bl}/lol/match/v5/matches/{mid}", key)["info"]
            if info["gameDuration"] < 900:
                continue
            yama = ".".join(info["gameVersion"].split(".")[:2])
            oyuncular = info["participants"]
            db.execute("DELETE FROM kayit WHERE mac=?", (mid,))  # eski, koridorsuz kayıt
            for p in oyuncular:
                rakip = next((r["championName"] for r in oyuncular
                              if r["teamId"] != p["teamId"] and r["teamPosition"] == p["teamPosition"]), "")
                esya = [p[f"item{i}"] for i in range(6) if p[f"item{i}"]]
                db.execute("INSERT INTO kayit VALUES(?,?,?,?,?,?,?)",
                           (mid, yama, p["championName"].lower(), rakip.lower(),
                            json.dumps(esya), p["win"], p["teamPosition"]))
            db.commit()
            yaz(f"Toplanan maç: {db.execute('SELECT COUNT(DISTINCT mac) FROM kayit').fetchone()[0]}")


def oyun_verisi():
    surum = getir(f"{DD}/api/versions.json")[0]
    esya = getir(f"{DD}/cdn/{surum}/data/tr_TR/item.json")["data"]
    samp = getir(f"{DD}/cdn/{surum}/data/en_US/champion.json")["data"]
    tam = {int(k): v["name"] for k, v in esya.items()
           if not v.get("into") and (v["gold"]["total"] >= 2000 or "Boots" in v.get("tags", []))}
    return tam, {k.lower(): v for k, v in samp.items()}, ".".join(surum.split(".")[:2])


def oneri(sampiyon, rakip, tam, yama):
    db = db_ac()
    sorgu = "SELECT esyalar FROM kayit WHERE kazandi=1 AND yama=? AND sampiyon=?"
    satirlar = db.execute(sorgu + " AND rakip=?", (yama, sampiyon, rakip)).fetchall()
    kaynak = "eşleşmeye özel"
    if len(satirlar) < 10:
        satirlar = db.execute(sorgu, (yama, sampiyon)).fetchall()
        kaynak = "şampiyon geneli (eşleşme verisi az)"
    if not satirlar:
        return "Bu yamada bu şampiyon için veri yok, biraz daha maç topla."
    sayac = Counter(i for (e,) in satirlar for i in set(json.loads(e)) if i in tam)
    liste = "\n".join(f"  {tam[i]}  (%{100 * n / len(satirlar):.0f})" for i, n in sayac.most_common(7))
    return f"{kaynak}, {len(satirlar)} kazanılan maç:\n{liste}"


def canli_analiz():
    ctx = ssl._create_unverified_context()  # yalnızca bilgisayarındaki oyun istemcisi için
    with urlopen("https://127.0.0.1:2999/liveclientdata/allgamedata", context=ctx, timeout=5) as r:
        veri = json.load(r)
    tam, samp, yama = oyun_verisi()
    kod = lambda p: p["rawChampionName"].split("_")[-1].lower()
    ben_id = veri["activePlayer"]["riotId"]
    ben = next(p for p in veri["allPlayers"] if p["riotId"] == ben_id)
    dusman = [p for p in veri["allPlayers"] if p["team"] != ben["team"]]
    rakip = next((p for p in dusman if ben["position"] and p["position"] == ben["position"]), None)

    cikti = [f"Sen: {ben['championName']}  |  Rakip: {rakip['championName'] if rakip else 'belirsiz'}", "",
             oneri(kod(ben), kod(rakip) if rakip else "", tam, yama), "", "Rakip takıma göre:"]
    bilgi = [samp[kod(p)]["info"] for p in dusman if kod(p) in samp]
    buyu = sum(b["magic"] > b["attack"] for b in bilgi)
    if buyu >= 3:
        cikti.append("  Büyü hasarı ağırlıklı: büyü direnci al.")
    elif buyu <= 1:
        cikti.append("  Fiziksel hasar ağırlıklı: zırh al.")
    else:
        cikti.append("  Karışık hasar: en çok beslenen rakibe göre savunma seç.")
    iyilesen = [p["championName"] for p in dusman if kod(p) in IYILESEN]
    if iyilesen:
        cikti.append(f"  {', '.join(iyilesen)} iyileşiyor: Ağır Yaralar veren bir eşya al.")
    lider = max(dusman, key=lambda p: p["scores"]["kills"] * 2 + p["scores"]["assists"] - p["scores"]["deaths"])
    cikti.append(f"  En tehlikeli rakip: {lider['championName']}")
    return "\n".join(cikti)


def main():
    pencere = tk.Tk()
    pencere.title("LoL Build")
    ust = ttk.Frame(pencere, padding=10)
    ust.pack(fill="x")
    ttk.Label(ust, text="API anahtarı").pack(side="left")
    key = ttk.Entry(ust, width=28, show="*")
    key.pack(side="left", padx=5)
    sunucu = ttk.Combobox(ust, values=list(SUNUCULAR), width=6, state="readonly")
    sunucu.set("TR")
    sunucu.pack(side="left")
    metin = tk.Text(pencere, width=80, height=22, padx=10, pady=10)
    durum = ttk.Label(pencere, padding=5)
    dur = threading.Event()

    def yaz(m):
        pencere.after(0, lambda: durum.config(text=m))

    def goster(m):
        pencere.after(0, lambda: (metin.delete("1.0", "end"), metin.insert("end", m)))

    def arka(is_):
        def calis():
            try:
                is_()
            except Exception as e:
                goster(f"Hata: {e}")
        threading.Thread(target=calis, daemon=True).start()

    calisan = []

    def veri_topla():
        if calisan and calisan[-1].is_alive():
            return
        dur.clear()
        k, s = key.get().strip(), sunucu.get()

        def calis():
            try:
                topla(k, s, yaz, dur)
                yaz("Toplama durdu.")
            except Exception as e:
                yaz(f"Toplama hatası: {e}")
        calisan.append(threading.Thread(target=calis, daemon=True))
        calisan[-1].start()

    ttk.Button(ust, text="Veri topla", command=veri_topla).pack(side="left", padx=5)
    ttk.Button(ust, text="Durdur", command=dur.set).pack(side="left")
    ttk.Button(ust, text="Canlı maçı analiz et",
               command=lambda: arka(lambda: goster(canli_analiz()))).pack(side="left", padx=5)
    metin.pack(fill="both", expand=True)
    durum.pack(anchor="w")
    pencere.mainloop()


if __name__ == "__main__":
    main()
