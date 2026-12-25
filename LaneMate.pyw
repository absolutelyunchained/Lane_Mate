"""Gerekli: py -m pip install pywebview pystray pillow  |  Yanında: lol_analiz.py, lol_build.py, arayuz.html"""
import ctypes, json, os, ssl, threading, time, unicodedata
from collections import Counter
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import pystray
import webview
from PIL import Image, ImageDraw
import lol_build
from lol_analiz import SUNUCULAR, getir

EV = os.path.expanduser("~")
AYAR, LP = os.path.join(EV, "lol_ayar.json"), os.path.join(EV, "lol_lp.json")
lol_build.DB = os.path.join(EV, "lol_veri.db")
HATA = {401: "API anahtarı geçersiz.", 403: "Anahtarın süresi dolmuş.", 404: "Oyuncu bulunamadı.",
        429: "Çok fazla istek. 2 dakika bekle."}


def oku(yol):
    try:
        with open(yol, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def yaz(yol, veri):
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(veri, f)


class Api:
    def __init__(self):
        self._onbellek, self._dur, self._is, self._durum = {}, threading.Event(), None, ""

    def _riot(self, sunucu, yol, bolgesel=False):
        ev = SUNUCULAR[sunucu][1 if bolgesel else 0]
        try:
            return getir(f"https://{ev}.api.riotgames.com{yol}", oku(AYAR).get("key"))
        except HTTPError as e:
            raise Exception(HATA.get(e.code, f"Riot hatası: {e.code}"))

    def _puuid(self, riot_id, sunucu):
        # görünmez karakterleri at, fazla boşlukları teke indir
        temiz = "".join(c for c in riot_id if unicodedata.category(c) != "Cf")
        ad, etiket = (" ".join(x.split()) for x in temiz.rsplit("#", 1))
        return self._riot(sunucu, f"/riot/account/v1/accounts/by-riot-id/{quote(ad)}/{quote(etiket)}", True)["puuid"]

    def _solo(self, puuid, sunucu):
        ligler = self._riot(sunucu, f"/lol/league/v4/entries/by-puuid/{puuid}")
        return next((l for l in ligler if l["queueType"] == "RANKED_SOLO_5x5"), None)

    def ayar(self):
        return oku(AYAR)

    def kaydet(self, veri):
        yaz(AYAR, {**oku(AYAR), **veri})
        self._onbellek.clear()

    def profil(self, riot_id, sunucu):
        kayit = self._onbellek.get((riot_id, sunucu))
        if kayit and time.time() - kayit[0] < 300:
            return kayit[1]
        puuid = self._puuid(riot_id, sunucu)
        solo = self._solo(puuid, sunucu)
        gecmis = oku(LP)
        liste = gecmis.setdefault(f"{riot_id.lower()}|{sunucu}", [])
        if solo:
            nokta = [solo["tier"], solo["rank"], solo["leaguePoints"]]
            if not liste or liste[-1][1:] != nokta:
                liste.append([time.strftime("%d.%m %H:%M"), *nokta])
                yaz(LP, gecmis)
        maclar = []
        for mid in self._riot(sunucu, f"/lol/match/v5/matches/by-puuid/{puuid}/ids?count=15", True):
            info = self._riot(sunucu, f"/lol/match/v5/matches/{mid}", True)["info"]
            herkes = [{"ad": p.get("riotIdGameName") or p["championName"], "s": p["championName"],
                       "ben": p["puuid"] == puuid, "takim": p["teamId"], "yol": p["teamPosition"],
                       "w": p["win"], "k": p["kills"], "d": p["deaths"], "a": p["assists"],
                       "hasar": p["totalDamageDealtToChampions"],
                       "cs": round((p["totalMinionsKilled"] + p["neutralMinionsKilled"]) / max(info["gameDuration"] / 60, 1), 1),
                       "esya": [p[f"item{i}"] for i in range(6) if p[f"item{i}"]]} for p in info["participants"]]
            maclar.append({"kuyruk": info["queueId"], "herkes": herkes})
        zor = Counter()
        for m in maclar:
            ben = next(p for p in m["herkes"] if p["ben"])
            if not ben["w"] and ben["yol"]:
                zor.update(p["s"] for p in m["herkes"] if p["takim"] != ben["takim"] and p["yol"] == ben["yol"])
        sonuc = {
            "ad": riot_id, "solo": solo, "lp": liste[-30:], "maclar": maclar, "zor": zor.most_common(4),
            "ikon": self._riot(sunucu, f"/lol/summoner/v4/summoners/by-puuid/{puuid}")["profileIconId"],
            "ustalik": self._riot(sunucu, f"/lol/champion-mastery/v4/champion-masteries/by-puuid/{puuid}/top?count=5")}
        self._onbellek[riot_id, sunucu] = (time.time(), sonuc)
        return sonuc

    def siralama(self):
        ayar = oku(AYAR)
        kisiler = list(ayar.get("arkadaslar", []))
        if ayar.get("ad"):
            kisiler.append([ayar["ad"], ayar.get("sunucu", "TR")])
        return [{"ad": a, "sunucu": s, "solo": self._solo(self._puuid(a, s), s)} for a, s in kisiler]

    def oneri(self, sampiyon, rakip):
        db = lol_build.db_ac()
        sorgu = "SELECT esyalar FROM kayit WHERE kazandi=1 AND sampiyon=?"

        def say(ek, degerler):
            satirlar = db.execute(sorgu + ek, degerler).fetchall()
            c = Counter(i for (e,) in satirlar for i in set(json.loads(e)))
            return {"mac": len(satirlar), "esya": [[i, round(100 * n / len(satirlar))] for i, n in c.most_common()]}
        return {"ben": sampiyon, "rakip": rakip, "genel": say("", (sampiyon,)),
                "ozel": say(" AND rakip=?", (sampiyon, rakip))}

    def canli(self):
        secim = []
        lol_build.oneri = lambda s, r, *_: secim.extend([s, r]) or ""
        metin = lol_build.canli_analiz()
        sonuc = self.oneri(*secim)
        sonuc["ipucu"] = metin.split("Rakip takıma göre:")[-1].strip()
        return sonuc

    def mactami(self):
        try:
            ctx = ssl._create_unverified_context()  # yalnızca yerel oyun istemcisi
            with urlopen("https://127.0.0.1:2999/liveclientdata/allgamedata", context=ctx, timeout=3) as r:
                return bool(json.load(r).get("allPlayers"))
        except Exception:
            return False

    def topla(self):
        if self._is and self._is.is_alive():
            return
        ayar = oku(AYAR)
        self._dur.clear()
        self._durum = "Veri toplanıyor..."

        def calis():
            try:
                lol_build.topla(ayar.get("key"), ayar.get("sunucu", "TR"),
                                lambda m: setattr(self, "_durum", m), self._dur)
                self._durum = "Toplama durdu."
            except Exception as e:
                self._durum = f"Veri toplama hatası: {e}"
        self._is = threading.Thread(target=calis, daemon=True)
        self._is.start()

    def durdur(self):
        self._dur.set()

    def durum(self):
        return self._durum


KLASOR = os.path.dirname(os.path.abspath(__file__))
IKON = os.path.join(KLASOR, "lanemate.ico")


def ikon_ciz():
    """LaneMate simgesi: altın çerçeve içinde iki koridor çizgisi."""
    r = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    c = ImageDraw.Draw(r)
    c.rounded_rectangle((8, 8, 248, 248), 56, fill="#0b1630", outline="#c8aa6e", width=12)
    c.line((62, 194, 194, 62), fill="#c8aa6e", width=26)
    c.line((62, 112, 62, 62, 112, 62), fill="#3fa7ff", width=22)
    c.line((144, 194, 194, 194, 194, 144), fill="#ff5566", width=22)
    r.save(IKON, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
    return r


def pencere_ikonu():
    """Windows'ta sol üstteki ve görev çubuğundaki simgeyi değiştirir."""
    u = ctypes.windll.user32
    u.FindWindowW.restype = u.LoadImageW.restype = ctypes.c_void_p
    u.SendMessageW.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
    pencere = u.FindWindowW(None, "LaneMate")
    for tur, boy in ((0, 16), (1, 48)):
        resim = u.LoadImageW(None, IKON, 1, boy, boy, 0x10)
        u.SendMessageW(pencere, 0x80, tur, resim)


def baslat():
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LaneMate")
    resim = ikon_ciz()
    pencere = webview.create_window("LaneMate", os.path.join(KLASOR, "arayuz.html"), js_api=Api(),
                                    width=1200, height=800, background_color="#060b17")

    def ac(*_):
        pencere.show()
        pencere.restore()

    tepsi = pystray.Icon("LaneMate", resim, "LaneMate", pystray.Menu(
        pystray.MenuItem("Aç", ac, default=True),
        pystray.MenuItem("Çıkış", lambda *_: pencere.destroy())))
    pencere.events.shown += pencere_ikonu
    pencere.events.minimized += pencere.hide  # küçültünce sadece gizli simgelerde kalır
    tepsi.run_detached()
    webview.start()
    tepsi.stop()


if __name__ == "__main__":
    baslat()
