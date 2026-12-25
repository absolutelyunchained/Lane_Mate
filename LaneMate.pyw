"""Gerekli: py -m pip install pywebview pystray pillow  |  Yanında: lol_analiz.py, lol_build.py, arayuz.html"""
import base64, ctypes, json, os, ssl, threading, time, unicodedata
from collections import Counter
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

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

    def _istemci_maclari(self, riot_id):
        """ARAM: Şamata maçları (queue 2400), açık olan LoL istemcisinden okunur."""
        yollar = [os.path.join(d, "Riot Games", "League of Legends", "lockfile") for d in ("C:\\", "D:\\", "E:\\")]
        kilit = next((y for y in yollar if os.path.exists(y)), None)
        if not kilit:
            return [], "Şamata maçları için LoL istemcisi açık olmalı."
        try:
            with open(kilit) as f:
                _, _, port, sifre, _ = f.read().split(":")
            baslik = {"Authorization": "Basic " + base64.b64encode(f"riot:{sifre}".encode()).decode()}
            ctx = ssl._create_unverified_context()  # yalnızca yerel istemci

            def iste(yol):
                with urlopen(Request(f"https://127.0.0.1:{port}{yol}", headers=baslik), context=ctx, timeout=10) as r:
                    return json.load(r)

            ben = iste("/lol-summoner/v1/current-summoner")
            sade = lambda t: "".join(t.split()).lower()
            if sade(f"{ben['gameName']}#{ben['tagLine']}") != sade(riot_id):
                return [], ""  # istemci yalnızca kendi hesabın için kullanılıyor
            surum = getir("https://ddragon.leagueoflegends.com/api/versions.json")[0]
            veri = getir(f"https://ddragon.leagueoflegends.com/cdn/{surum}/data/en_US/champion.json")["data"]
            adlar = {int(v["key"]): k for k, v in veri.items()}
            liste = iste("/lol-match-history/v1/products/lol/current-summoner/matches?begIndex=0&endIndex=39")
            maclar = []
            for oyun in [g for g in liste["games"]["games"] if g["queueId"] == 2400][:15]:
                d = iste(f"/lol-match-history/v1/games/{oyun['gameId']}")
                kim = {i["participantId"]: i["player"] for i in d["participantIdentities"]}
                herkes = []
                for p in d["participants"]:
                    st, oyuncu = p["stats"], kim[p["participantId"]]
                    sampiyon = adlar.get(p["championId"], "?")
                    herkes.append({
                        "ad": oyuncu.get("gameName") or sampiyon, "s": sampiyon,
                        "ben": oyuncu.get("puuid") == ben["puuid"], "takim": p["teamId"], "yol": "",
                        "w": st["win"], "k": st["kills"], "d": st["deaths"], "a": st["assists"],
                        "hasar": st["totalDamageDealtToChampions"],
                        "cs": round((st["totalMinionsKilled"] + st["neutralMinionsKilled"]) / max(d["gameDuration"] / 60, 1), 1),
                        "esya": [st[f"item{i}"] for i in range(6) if st.get(f"item{i}")]})
                if any(p["ben"] for p in herkes):
                    maclar.append({"kuyruk": 2400, "zaman": d["gameCreation"], "herkes": herkes})
            return maclar, ""
        except Exception as e:
            return [], f"Şamata maçları okunamadı: {e}"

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
            maclar.append({"kuyruk": info["queueId"], "zaman": info["gameCreation"], "herkes": herkes})
        samata, uyari = self._istemci_maclari(riot_id)
        maclar = sorted(maclar + samata, key=lambda m: m["zaman"], reverse=True)
        zor = Counter()
        for m in maclar:
            ben = next(p for p in m["herkes"] if p["ben"])
            if not ben["w"] and ben["yol"]:
                zor.update(p["s"] for p in m["herkes"] if p["takim"] != ben["takim"] and p["yol"] == ben["yol"])
        sonuc = {
            "uyari": uyari, "ad": riot_id, "solo": solo, "lp": liste[-30:], "maclar": maclar, "zor": zor.most_common(4),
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

    def _aram_topla(self):
        """İstemcideki maç geçmişlerinden ARAM / Şamata verisi toplar (en fazla 300 yeni maç)."""
        yol = next((y for y in (os.path.join(d, "Riot Games", "League of Legends", "lockfile")
                                for d in ("C:\\", "D:\\", "E:\\")) if os.path.exists(y)), None)
        if not yol:
            raise Exception("LoL istemcisi açık olmalı.")
        with open(yol) as f:
            _, _, port, sifre, _ = f.read().split(":")
        baslik = {"Authorization": "Basic " + base64.b64encode(f"riot:{sifre}".encode()).decode()}
        ctx = ssl._create_unverified_context()

        def iste(adres):
            time.sleep(0.3)  # istemciyi yormamak için
            with urlopen(Request(f"https://127.0.0.1:{port}{adres}", headers=baslik), context=ctx, timeout=10) as r:
                return json.load(r)

        surum = getir("https://ddragon.leagueoflegends.com/api/versions.json")[0]
        veri = getir(f"https://ddragon.leagueoflegends.com/cdn/{surum}/data/en_US/champion.json")["data"]
        adlar = {int(v["key"]): k.lower() for k, v in veri.items()}
        db = lol_build.db_ac()
        db.execute("CREATE TABLE IF NOT EXISTS augment(mac TEXT, sampiyon TEXT, no INT)")
        sira = [iste("/lol-summoner/v1/current-summoner")["puuid"]]
        gorulen, yeni = set(sira), 0
        while sira and yeni < 300 and not self._dur.is_set():
            try:
                gecmis = iste(f"/lol-match-history/v1/products/lol/{sira.pop(0)}/matches?begIndex=0&endIndex=19")
            except Exception:
                continue
            for g in gecmis["games"]["games"]:
                tur = {2400: "SAMATA", 450: "ARAM"}.get(g["queueId"])
                mac = f"LCU_{g['gameId']}"
                tablo = "augment" if tur == "SAMATA" else "kayit"
                if not tur or self._dur.is_set() or db.execute(f"SELECT 1 FROM {tablo} WHERE mac=?", (mac,)).fetchone():
                    continue
                d = iste(f"/lol-match-history/v1/games/{g['gameId']}")
                for i in d["participantIdentities"]:
                    p = i["player"].get("puuid")
                    if p and p not in gorulen:
                        gorulen.add(p)
                        sira.append(p)
                yama = ".".join(d["gameVersion"].split(".")[:2])
                db.execute("DELETE FROM kayit WHERE mac=?", (mac,))
                for p in d["participants"]:
                    st = p["stats"]
                    if tur == "SAMATA":
                        for n in range(1, 7):
                            if st.get(f"playerAugment{n}"):
                                db.execute("INSERT INTO augment VALUES(?,?,?)",
                                           (mac, adlar.get(p["championId"], "?"), st[f"playerAugment{n}"]))
                    esya = [st[f"item{i}"] for i in range(6) if st.get(f"item{i}")]
                    db.execute("INSERT INTO kayit VALUES(?,?,?,?,?,?,?)",
                               (mac, yama, adlar.get(p["championId"], "?"), "", json.dumps(esya), st["win"], tur))
                db.commit()
                yeni += 1
                self._durum = f"Yeni ARAM / Şamata maçı: {yeni}"
        self._durum = f"ARAM / Şamata toplama bitti, {yeni} yeni maç."

    def aram_topla(self):
        if self._is and self._is.is_alive():
            return
        self._dur.clear()
        self._durum = "ARAM / Şamata verisi toplanıyor..."

        def calis():
            try:
                self._aram_topla()
            except Exception as e:
                self._durum = f"Veri toplama hatası: {e}"
        self._is = threading.Thread(target=calis, daemon=True)
        self._is.start()

    def oneri(self, sampiyon, rakip, yol=""):
        db = lol_build.db_ac()
        if yol not in ("TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY", "ARAM", "SAMATA"):
            yol = ""  # alıştırma / bot maçında koridor "NONE" gelebiliyor
        # bu koridorda hiç veri yoksa bütün koridorlara bak
        if yol not in ("", "ARAM", "SAMATA") and not db.execute(
                "SELECT 1 FROM kayit WHERE kazandi=1 AND sampiyon=? AND yol=?", (sampiyon, yol)).fetchone():
            yol = ""

        def say(rakip_adi):
            sorgu = "SELECT esyalar FROM kayit WHERE kazandi=1 AND sampiyon=?"
            degerler = [sampiyon]
            if not yol:
                sorgu += " AND IFNULL(yol, '') NOT IN ('ARAM', 'SAMATA')"
            for kolon, deger in (("rakip", rakip_adi), ("yol", yol)):
                if deger:
                    sorgu += f" AND {kolon}=?"
                    degerler.append(deger)
            satirlar = db.execute(sorgu, degerler).fetchall()
            c = Counter(i for (e,) in satirlar for i in set(json.loads(e)))
            return {"mac": len(satirlar), "esya": [[i, round(100 * n / len(satirlar))] for i, n in c.most_common()]}
        augment = []
        if yol == "SAMATA":  # Riot kuralı: augment için kazanma oranı gösterilmez, yalnızca seçilme oranı
            db.execute("CREATE TABLE IF NOT EXISTS augment(mac TEXT, sampiyon TEXT, no INT)")
            toplam = db.execute("SELECT COUNT(*) FROM kayit WHERE sampiyon=? AND yol='SAMATA'", (sampiyon,)).fetchone()[0]
            augment = [[no, min(100, round(100 * n / max(toplam, 1)))] for no, n in db.execute(
                "SELECT no, COUNT(*) FROM augment WHERE sampiyon=? GROUP BY no ORDER BY 2 DESC LIMIT 12", (sampiyon,))]
        return {"ben": sampiyon, "rakip": rakip, "yol": yol, "augment": augment, "genel": say(""),
                "ozel": say(rakip) if rakip else None}

    def _lcu(self):
        for d in ("C:\\", "D:\\", "E:\\"):
            yol = os.path.join(d, "Riot Games", "League of Legends", "lockfile")
            if os.path.exists(yol):
                break
        else:
            raise Exception("LoL istemcisi açık değil.")
        with open(yol) as f:
            _, _, port, sifre, _ = f.read().split(":")
        baslik = {"Authorization": "Basic " + base64.b64encode(f"riot:{sifre}".encode()).decode()}

        def iste(adres):
            ctx = ssl._create_unverified_context()  # yalnızca yerel istemci
            with urlopen(Request(f"https://127.0.0.1:{port}{adres}", headers=baslik), context=ctx, timeout=5) as r:
                return json.load(r)
        return iste

    def _istemciden(self):
        iste = self._lcu()
        asama = iste("/lol-gameflow/v1/gameflow-phase")
        if asama not in ("ChampSelect", "GameStart", "InProgress"):
            raise Exception("Şu an şampiyon seçiminde veya maçta değilsin.")
        ben_id = iste("/lol-summoner/v1/current-summoner")["puuid"]
        oturum = iste("/lol-gameflow/v1/session")
        surum = getir("https://ddragon.leagueoflegends.com/api/versions.json")[0]
        veri = getir(f"https://ddragon.leagueoflegends.com/cdn/{surum}/data/en_US/champion.json")["data"]
        adlar = {int(v["key"]): k.lower() for k, v in veri.items()}
        oyuncular = []

        def ekle(p, dost, ben, sampiyon_id, isim_goster):
            if sampiyon_id not in adlar:
                return
            isim = ""
            if isim_goster and p.get("puuid"):
                try:
                    isim = iste(f"/lol-summoner/v2/summoners/puuid/{p['puuid']}").get("gameName", "")
                except Exception:
                    pass
            yol = (p.get("assignedPosition") or p.get("selectedPosition") or "").upper()
            oyuncular.append({"s": adlar[sampiyon_id], "dost": dost, "ben": ben, "ad": isim,
                              "yol": yol, "skor": [0, 0, 0]})

        if asama == "ChampSelect":
            secim = iste("/lol-champ-select/v1/session")
            for takim, dost in ((secim["myTeam"], True), (secim["theirTeam"], False)):
                for p in takim:
                    # seçim ekranında isimler gizli olabildiği için gösterilmez
                    ekle(p, dost, p["cellId"] == secim["localPlayerCellId"], p.get("championId"), False)
        else:
            oyun = oturum["gameData"]
            secimler = {x.get("puuid"): x.get("championId") for x in oyun.get("playerChampionSelections", [])}
            takimlar = [oyun["teamOne"], oyun["teamTwo"]]
            takimlar.sort(key=lambda t: not any(p.get("puuid") == ben_id for p in t))
            for takim, dost in zip(takimlar, (True, False)):
                for p in takim:
                    ekle(p, dost, p.get("puuid") == ben_id, p.get("championId") or secimler.get(p.get("puuid")), True)

        ben = next((p for p in oyuncular if p["ben"]), None)
        if not ben:
            raise Exception("Henüz şampiyon seçmedin. Seçince tekrar dene.")
        rakip = next((p for p in oyuncular if not p["dost"] and ben["yol"] and p["yol"] == ben["yol"]), None)
        aram = ""
        if oturum.get("map", {}).get("id") == 12:
            aram = "SAMATA" if oturum["gameData"]["queue"]["id"] == 2400 else "ARAM"
        sonuc = self.oneri(ben["s"], rakip["s"] if rakip and not aram else "", aram or ben["yol"])
        sonuc.update(oyuncular=oyuncular, aram=bool(aram), iyilesen=sorted(lol_build.IYILESEN))
        return sonuc

    def canli(self):
        try:
            ctx = ssl._create_unverified_context()  # yalnızca yerel oyun istemcisi
            with urlopen("https://127.0.0.1:2999/liveclientdata/allgamedata", context=ctx, timeout=5) as r:
                veri = json.load(r)
        except Exception:
            return self._istemciden()  # oyun henüz açılmadıysa: seçim / yükleme ekranı
        kod = lambda p: p["rawChampionName"].split("_")[-1].lower()
        ben = next(p for p in veri["allPlayers"] if p.get("riotId") == veri["activePlayer"].get("riotId"))
        rakip = next((p for p in veri["allPlayers"] if ben["position"] and p["team"] != ben["team"]
                      and p["position"] == ben["position"]), None)
        oyun = veri["gameData"]
        aram = ""
        if oyun.get("mapNumber") == 12:
            aram = "ARAM" if oyun.get("gameMode") == "ARAM" else "SAMATA"
        sonuc = self.oneri(kod(ben), "" if aram else (kod(rakip) if rakip else ""), aram or ben["position"])
        sonuc["oyuncular"] = [{"s": kod(p), "dost": p["team"] == ben["team"], "ben": p is ben, "ad": p.get("riotIdGameName", ""),
                                "skor": [p["scores"]["kills"], p["scores"]["deaths"], p["scores"]["assists"]]}
                              for p in veri["allPlayers"]]
        sonuc["aram"] = bool(aram)
        sonuc["iyilesen"] = sorted(lol_build.IYILESEN)
        return sonuc

    def mactami(self):
        """Durum değiştikçe farklı bir metin döner; arayüz buna bakıp ekranı yeniler."""
        try:
            iste = self._lcu()
            asama = iste("/lol-gameflow/v1/gameflow-phase")
            if asama == "ChampSelect":
                secim = iste("/lol-champ-select/v1/session")
                return "secim " + str([p.get("championId") for p in secim["myTeam"] + secim["theirTeam"]])
            return "oyun" if asama in ("GameStart", "InProgress") else ""
        except Exception:
            return ""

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


def zaten_acik():
    """İkinci kez açılırsa yeni kopya başlatmaz, açık olanı öne getirir."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW(None, False, "LaneMate_tek_kopya")
    if ctypes.get_last_error() != 183:  # ERROR_ALREADY_EXISTS
        return False
    u = ctypes.windll.user32
    u.FindWindowW.restype = ctypes.c_void_p
    u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    pencere = u.FindWindowW(None, "LaneMate")
    if pencere:
        u.ShowWindow(pencere, 5)  # gizliyse göster
        u.ShowWindow(pencere, 9)  # küçükse büyüt
        u.SetForegroundWindow(pencere)
    return True


def baslat():
    if zaten_acik():
        return
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("LaneMate")
    resim = ikon_ciz()
    pencere = webview.create_window("LaneMate", os.path.join(KLASOR, "arayuz.html"), js_api=Api(),
                                    width=1200, height=800, background_color="#060b17")

    def ac(*_):
        pencere.show()
        pencere.restore()

    def cikis(*_):
        tepsi.stop()      # simgeyi kaldır
        os._exit(0)       # programı tamamen kapat

    tepsi = pystray.Icon("LaneMate", resim, "LaneMate", pystray.Menu(
        pystray.MenuItem("Aç", ac, default=True),
        pystray.MenuItem("Çıkış", cikis)))
    pencere.events.shown += pencere_ikonu
    pencere.events.minimized += pencere.hide  # küçültünce sadece gizli simgelerde kalır
    tepsi.run_detached()
    webview.start()
    cikis()  # pencere X ile kapatıldı


if __name__ == "__main__":
    baslat()
