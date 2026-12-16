"""Build de los mejores con un campeón, y la tuya contra la suya.
Uso: python scripts/builds.py <Campeón> [rol]     (rol: top, mid, jungla, bot, support; sin rol, cualquiera)
     python scripts/builds.py --pool              (tus campeones con 10+ partidas → datos/analisis-builds-<fecha>.md)
     python scripts/builds.py --subir             (admin: sube las de los mejores de builds.json al backend, para todos)
     python scripts/builds.py --ladder [N]        (admin, de noche: builds Master+ de todos los campeones con N partidas; reanudable)

Fuentes:
  Los mejores: Riot API (necesita RIOT_KEY). Challenger y Grandmaster de LAN (la1) y Corea (kr), de más a menos LP;
    los 2 primeros de cada región que tienen maestría en el campeón y lo jugaron en los últimos 14 días;
    de sus últimas 20 ranked, las partidas con ese campeón (y rol) y su timeline. Unas 100–250 llamadas la primera vez
    (~1.2 s entre cada una por el límite de la dev key); todo queda en caché en datos/meta/ (no se sube a git).
  Tú: datos/raw (sin red).
  Nombres de ítems y runas: Data Dragon (público, sin key), en caché en datos/meta/ddragon/.

Qué es la build: los 3 primeros ítems legendarios en el orden en que se compraron (ITEM_PURCHASED del timeline,
quitando los ITEM_UNDO), las primeras botas de tier 2, la runa principal con su página más común y el orden en que
se maximizan Q/W/E (el que llega antes a 3 puntos va primero). Cada posición se resume con el ítem más común.
`--pool` además guarda datos/meta/builds.json, que draft.py lee (sin red) para mostrar la build en champ select
(la de los mejores; si no hay, por ejemplo con la key caducada, la tuya)."""
import json, math, os, pathlib, re, sys, time, urllib.error, urllib.request
from collections import Counter
import score  # cargar_partida: la lectura común de datos/raw
from datetime import datetime

if __name__ == "__main__": sys.stdout.reconfigure(encoding="utf-8")
BASE = pathlib.Path(__file__).resolve().parent.parent
RAW = pathlib.Path(os.environ.get("DATOS_DIR") or BASE / "datos" / "raw")
META = pathlib.Path(os.environ.get("META_DIR") or BASE / "datos" / "meta")
ROLES = {"top": "TOP", "jungla": "JUNGLE", "jungle": "JUNGLE", "mid": "MIDDLE", "bot": "BOTTOM", "adc": "BOTTOM",
         "support": "UTILITY", "sup": "UTILITY"}
REGIONES = {"la1": "americas", "kr": "asia", "euw1": "europe"}
DIA = 86400
SKILL = "QWER"


class SinKey(Exception): pass


def get(url, ttl=None, riot=False, guardar=True):
    """JSON de la URL, con caché en datos/meta/ (ttl en s; None = para siempre). 404 → None. Sin key/401/403 → SinKey.
    guardar=False: sin caché (partidas y timelines del rastreo de matchups: pesan ~900 KB y se descartan tras la fila)."""
    f = META / "cache" / (re.sub(r"[^\w.-]+", "_", url.split("://", 1)[1])[:180] + ".json")
    if guardar and f.exists() and (ttl is None or time.time() - f.stat().st_mtime < ttl):
        return json.loads(f.read_text(encoding="utf-8"))
    hdr = {"User-Agent": "plan-challenger"}
    if riot:
        if not os.environ.get("RIOT_KEY"): raise SinKey("falta RIOT_KEY")
        hdr["X-Riot-Token"] = os.environ["RIOT_KEY"]  # nunca se guarda: la caché es solo la respuesta
    for intento in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30) as r:
                data = json.load(r)
            break
        except urllib.error.HTTPError as e:
            if e.code == 404: data = None; break
            if e.code in (401, 403): raise SinKey(f"Riot respondió {e.code}: renueva RIOT_KEY")
            if e.code == 429 and intento < 3: time.sleep(int(e.headers.get("Retry-After", 10))); continue
            if e.code < 500 or intento == 3: raise
            time.sleep(5)
    if riot: time.sleep(1.2)  # dev key: 100 llamadas cada 2 min
    if not guardar: return data
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(data), encoding="utf-8")
    return data


def ddragon():
    """(ítems {id: dict}, runas {id: nombre}, campeones {nombre normalizado: (id, key numérica, clase)}) de Data Dragon en español."""
    v = get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=DIA)[0]
    cdn = f"https://ddragon.leagueoflegends.com/cdn/{v}/data/es_MX/"
    items = get(cdn + "item.json")["data"]
    runas = {}
    for s in get(cdn + "runesReforged.json"):
        runas[s["id"]] = s["name"]
        for slot in s["slots"]:
            for r in slot["runes"]: runas[r["id"]] = r["name"]
    cs = get(cdn + "champion.json")["data"].values()
    champs = {norm(c["id"]): (c["id"], int(c["key"]), c["tags"][0]) for c in cs}  # tags[0] = clase principal (Mage, Fighter…)
    champs.update({norm(c["name"]): (c["id"], int(c["key"]), c["tags"][0]) for c in cs})
    return items, runas, champs


# Lo que dice el cliente de cada árbol (resumen en español): el «por qué» del estilo de juego de la página.
ARBOLES = {8000: "ataques mejorados y daño sostenido", 8100: "daño explosivo y acceso al objetivo", 8200: "habilidades potenciadas y manejo de recursos",
           8300: "herramientas creativas y romper reglas", 8400: "aguante y control de masas"}


def runas_info():
    """{id: {nombre, corto, icon}} de árboles y runas (Data Dragon es_MX, en caché). corto = primera frase del shortDesc sin HTML."""
    v = get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=DIA)[0]
    limpio = lambda t: re.sub(r"\s+([.,:;])", r"\1", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t or ""))).strip()
    corta = lambda t: t if len(t) <= 160 else t[:160].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    out = {}
    for st in get(f"https://ddragon.leagueoflegends.com/cdn/{v}/data/es_MX/runesReforged.json"):
        out[st["id"]] = {"nombre": st["name"], "corto": ARBOLES.get(st["id"], ""), "icon": st["icon"]}
        for slot in st["slots"]:
            for r in slot["runes"]:
                c = limpio(r.get("shortDesc")); c = re.split(r"(?<=[.!])\s", c, 1)[0]
                out[r["id"]] = {"nombre": r["name"], "corto": corta(c), "icon": r["icon"]}
    return out


def campeones():
    """[[id, nombre en español], …] de todos los campeones (Data Dragon, en caché), por nombre: el buscador de Selección."""
    v = get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=DIA)[0]
    cs = get(f"https://ddragon.leagueoflegends.com/cdn/{v}/data/es_MX/champion.json")["data"].values()
    return sorted(([c["id"], c["name"]] for c in cs), key=lambda x: x[1])


def norm(s): return "".join(c for c in s.lower() if c.isalnum())


def legendario(it): return bool(it) and not it.get("into") and it["gold"]["total"] >= 2000 and "Boots" not in it.get("tags", []) \
    and it.get("maps", {}).get("11", True)
def botas(it, iid): return bool(it) and "Boots" in it.get("tags", []) and iid != "1001"


def build_de(match, timeline, puuid, items):
    """La build de `puuid` en una partida: dict(champ, pos, win, core [ids], botas, runas (estilo, keystone, página), skills)."""
    p = next(x for x in match["info"]["participants"] if x["puuid"] == puuid)
    pid = next((x["participantId"] for x in timeline["info"]["participants"] if x["puuid"] == puuid), p["participantId"])
    compras, ups = [], []
    for fr in timeline["info"]["frames"]:
        for e in fr["events"]:
            if e.get("participantId") != pid: continue
            if e["type"] == "ITEM_PURCHASED": compras.append(str(e["itemId"]))
            elif e["type"] == "ITEM_UNDO" and str(e.get("beforeId")) in compras:
                del compras[len(compras) - 1 - compras[::-1].index(str(e["beforeId"]))]
            # un legendario vendido no es core (compra equivocada); las botas vendidas al final sí cuentan
            elif e["type"] == "ITEM_SOLD" and legendario(items.get(str(e.get("itemId")))) and str(e["itemId"]) in compras:
                del compras[len(compras) - 1 - compras[::-1].index(str(e["itemId"]))]
            elif e["type"] == "SKILL_LEVEL_UP" and e.get("levelUpType", "NORMAL") == "NORMAL": ups.append(e["skillSlot"])
    core = []
    for i in compras:
        if legendario(items.get(i)) and i not in core: core.append(i)
    rango, llega3 = Counter(), {}
    for n, s in enumerate(ups):
        rango[s] += 1
        if rango[s] == 3: llega3.setdefault(s, n)
    orden = sorted((1, 2, 3), key=lambda s: (llega3.get(s, math.inf), -rango[s]))
    st, sp = p["perks"]["styles"], p["perks"].get("statPerks") or {}
    riv = next((x["championName"] for x in match["info"]["participants"]
                if x.get("teamId") != p.get("teamId") and p["teamPosition"] and x["teamPosition"] == p["teamPosition"]), None)
    return dict(champ=p["championName"], pos=p["teamPosition"], win=p["win"], core=core[:3], rival=riv,
                botas=next((i for i in compras if botas(items.get(i), i)), None),
                runas=(st[0]["style"], st[0]["selections"][0]["perk"],
                       tuple(s["perk"] for s in st[0]["selections"]) + (st[1]["style"],) + tuple(s["perk"] for s in st[1]["selections"]),
                       tuple(sp.get(k) for k in ("offense", "flex", "defense"))),  # fragmentos, en el orden que pide el cliente
                skills=">".join(SKILL[s - 1] for s in orden))


def _pagina(bs):
    """(piedra más usada y sus partidas, su página más común, la página completa con fragmentos para el cliente o None).
    Las filas sin fragmentos no cuentan para la página completa."""
    ks = Counter(b["runas"][1] for b in bs).most_common(1)[0]
    pag = Counter(tuple(b["runas"][2]) for b in bs if b["runas"][1] == ks[0]).most_common(1)[0][0]
    frag = Counter(tuple(b["runas"][3]) for b in bs if b["runas"][1] == ks[0] and tuple(b["runas"][2]) == pag and len(b["runas"]) > 3 and None not in b["runas"][3])
    estilo = next(b["runas"][0] for b in bs if b["runas"][1] == ks[0])
    ids = dict(primaryStyleId=estilo, subStyleId=pag[4], selectedPerkIds=list(pag[:4]) + list(pag[5:7]) + list(frag.most_common(1)[0][0]))         if frag and len(pag) == 7 else None  # la página completa para importarla al cliente (con un clic del jugador o sola al fijar)
    return ks, pag, ids


def estilos(bs, runas, minimo=30, k=100, maximo=3):
    """Hasta 3 estilos de juego: grupos por (piedra angular, rama secundaria) con `minimo`+ partidas, ordenados por WR
    bayesiano encogido al WR de toda la muestra (3/3 no le gana a 60/100). [{id «8010-8400», nombre «Conquistador · Valor»,
    n, wr, wrb, uso, pagina_ids}]. Las filas pueden venir del JSONL (listas) o de agregar_ladder (tuplas)."""
    if not bs: return []
    p0, grupos = sum(bool(b["win"]) for b in bs) / len(bs), {}
    for b in bs: grupos.setdefault((b["runas"][1], b["runas"][2][4]), []).append(b)
    out = []
    for (ks, sub), g in grupos.items():
        if len(g) < minimo: continue
        w = sum(bool(b["win"]) for b in g)
        out.append(dict(id=f"{ks}-{sub}", nombre=f"{runas.get(ks, ks)} · {runas.get(sub, sub)}", n=len(g), wr=round(w / len(g), 3),
                        wrb=round((w + k * p0) / (len(g) + k), 3), uso=round(len(g) / len(bs), 3), pagina_ids=_pagina(g)[2]))
    return sorted(out, key=lambda e: (-e["wrb"], -e["n"]))[:maximo]


def resumir(bs, items, runas, minimo_estilo=30):
    """Lo más común de una lista de builds: dict(n, wr, core [(nombre, %)], botas, runa, pagina, skills, estilos) o None."""
    if not bs: return None
    n = len(bs); nom = lambda i: items.get(i, {}).get("name", i)
    core, usados = [], set()
    for k in range(3):
        c = Counter(b["core"][k] for b in bs if len(b["core"]) > k and b["core"][k] not in usados)
        if not c: break
        i, v = c.most_common(1)[0]; usados.add(i); core.append((nom(i), v / n, i))
    b_ = Counter(b["botas"] for b in bs if b["botas"])
    ks, pag, ids = _pagina(bs)
    sk = Counter(b["skills"] for b in bs).most_common(1)[0]
    return dict(n=n, pagina_ids=ids, wr=sum(b["win"] for b in bs) / n, core=core,
                botas=(nom(b_.most_common(1)[0][0]), b_.most_common(1)[0][1] / n) if b_ else None,
                runa=(runas.get(ks[0], ks[0]), ks[1] / n), pagina=[runas.get(r, r) for r in pag],
                skills=(sk[0], sk[1] / n), estilos=estilos(bs, runas, minimo_estilo))


def lineas(r, quien):
    """3 líneas de texto de un resumen (para draft.py y la consola)."""
    if not r: return [f"{quien}: sin partidas."]
    core = " → ".join(f"{c} ({p:.0%})" for c, p, _ in r["core"]) or "-"
    bot = f"{r['botas'][0]} ({r['botas'][1]:.0%})" if r["botas"] else "-"
    return [f"{quien} ({r['n']} partidas, WR {r['wr']:.0%}): {core}; botas {bot}",
            f"  Runas: {r['runa'][0]} ({r['runa'][1]:.0%}) · {', '.join(map(str, r['pagina'][1:4]))} · secundaria {r['pagina'][4]}",
            f"  Habilidades: {r['skills'][0]} ({r['skills'][1]:.0%})"]


def _partidas_de(e, plat, ruta, nombre, pos, partidas, quien):
    """[(match, timeline, puuid, quien)] de las partidas recientes de ese jugador con el campeón (y rol)."""
    out = []
    ids = get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/by-puuid/{e['puuid']}/ids?queue=420&count={partidas}",
              ttl=DIA, riot=True) or []
    for mid in ids:
        mt = get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/{mid}", riot=True)
        p = mt and next((x for x in mt["info"]["participants"] if x["puuid"] == e["puuid"]), None)
        if not p or p["championName"] != nombre or (pos and p["teamPosition"] != pos): continue
        tl = get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/{mid}/timeline", riot=True)
        if tl: out.append((mt, tl, e["puuid"], quien))
    return out


def onetrick(top, cid, ahora, dias=14):
    """True si el campeón es el MÁS jugado del jugador (primero de su maestría) y lo jugó en los últimos `dias`."""
    t = (top or [None])[0]
    return bool(t) and t.get("championId") == cid and ahora - (t.get("lastPlayTime") or 0) / 1000 <= dias * DIA


def mejores(cid, nombre, pos=None, por_region=2, partidas=20, ahora=None, top_n=100):
    """[(match, timeline, puuid, «REGIÓN, #puesto Challenger, LP»)] de los Challenger del top del ladder
    cuyo campeón MÁS jugado es este (onetricks de verdad, rank 1 primero). Si en el top no hay
    ninguno, cae a Challenger/Grandmaster que lo jugaron hace poco. Lanza SinKey sin key."""
    ahora = ahora or time.time()
    out = []
    for plat, ruta in REGIONES.items():
        chall = sorted((get(f"https://{plat}.api.riotgames.com/lol/league/v4/challengerleagues/by-queue/RANKED_SOLO_5x5", ttl=DIA, riot=True)
                        or {}).get("entries", []), key=lambda e: -e["leaguePoints"])
        hallados = 0
        for puesto, e in enumerate(chall[:top_n], 1):  # la maestría top-1 de cada uno queda en caché un día: sirve a todos los campeones
            top = get(f"https://{plat}.api.riotgames.com/lol/champion-mastery/v4/champion-masteries/by-puuid/{e['puuid']}/top?count=1",
                      ttl=DIA, riot=True)
            if not onetrick(top, cid, ahora): continue
            quien = f"{plat.upper()}, #{puesto} Challenger, {e['leaguePoints']} LP"  # sin nombre: a Riot le dijimos que no mostramos identidades
            ps = _partidas_de(e, plat, ruta, nombre, pos, partidas, quien)
            out += ps; hallados += bool(ps)
            if hallados >= por_region: break
    if out: return out
    for plat, ruta in REGIONES.items():  # respaldo: nadie del top lo tiene de más jugado
        lad = []
        for liga in ("challengerleagues", "grandmasterleagues"):
            lad += (get(f"https://{plat}.api.riotgames.com/lol/league/v4/{liga}/by-queue/RANKED_SOLO_5x5", ttl=DIA, riot=True) or {}).get("entries", [])
        lad.sort(key=lambda e: -e["leaguePoints"])
        hallados = 0
        for e in lad[:60]:
            m = get(f"https://{plat}.api.riotgames.com/lol/champion-mastery/v4/champion-masteries/by-puuid/{e['puuid']}/by-champion/{cid}", ttl=DIA, riot=True)
            if not m or ahora - m["lastPlayTime"] / 1000 > 14 * DIA: continue
            quien = f"{plat.upper()}, {e['leaguePoints']} LP"
            ps = _partidas_de(e, plat, ruta, nombre, pos, partidas, quien)
            out += ps; hallados += bool(ps)
            if hallados >= por_region: break
    return out

FILAS = META / "builds-filas.jsonl"  # una línea por partida del ladder: {id, parche, builds}; se reanuda saltando ids
LIGAS = ("challengerleagues", "grandmasterleagues", "masterleagues")


def parches_validos(version):
    """«15.22.1» de Data Dragon → {"15.22", "15.21"}: el parche actual y el anterior (en el 1 de temporada, solo el actual)."""
    a, b = (int(x) for x in version.split(".")[:2])
    return {f"{a}.{b}"} | ({f"{a}.{b - 1}"} if b > 1 else set())


def fila_ladder(match, timeline, ladder, items):
    """Las builds de los participantes de esa partida que están en el ladder Master+ (sin rol o remake: nada)."""
    if (match["info"].get("gameDuration") or 0) < 900: return []
    out = []
    for p in match["info"]["participants"]:
        if p.get("puuid") in ladder and p.get("teamPosition"):
            try: out.append(build_de(match, timeline, p["puuid"], items))
            except (KeyError, IndexError, StopIteration): pass  # una partida rara no tumba el rastreo
    return out


def rastrear_ladder(partidas=5000, por_jugador=20, regiones=None):
    """Admin, de noche: partidas ranked de jugadores Master+ (ladder de LA1, KR y EUW, intercalados por LP) y, de cada
    partida, la build de cada participante del ladder: ~2 llamadas por partida para hasta 10 builds. Reanudable (FILAS);
    lanza SinKey si la key caduca: lo bajado queda guardado. Devuelve cuántas partidas agregó."""
    import itertools
    items, _, _ = ddragon()
    validos = parches_validos(get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=DIA)[0])
    vistas = set()
    if FILAS.exists():
        for l in FILAS.read_text(encoding="utf-8").splitlines():
            try: vistas.add(json.loads(l)["id"])
            except (ValueError, KeyError): pass
    colas, ladder = [], set()
    for plat in regiones or REGIONES:
        es = [e for liga in LIGAS for e in (get(f"https://{plat}.api.riotgames.com/lol/league/v4/{liga}/by-queue/RANKED_SOLO_5x5", ttl=DIA, riot=True) or {}).get("entries", []) if e.get("puuid")]
        ladder |= {e["puuid"] for e in es}
        colas.append([(plat, e["puuid"]) for e in sorted(es, key=lambda e: -e["leaguePoints"])])
    nuevas = 0
    META.mkdir(parents=True, exist_ok=True)
    with FILAS.open("a", encoding="utf-8") as f:
        for plat, puuid in (x for t in itertools.zip_longest(*colas) for x in t if x):
            ruta = REGIONES[plat]
            for mid in get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/by-puuid/{puuid}/ids?queue=420&count={por_jugador}", ttl=DIA, riot=True) or []:
                if mid in vistas: continue
                vistas.add(mid)
                mt = get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/{mid}", riot=True, guardar=False)
                parche = ".".join(str((mt or {}).get("info", {}).get("gameVersion", "")).split(".")[:2])
                if not mt or parche not in validos or not any(p.get("puuid") in ladder for p in mt["info"]["participants"]):
                    f.write(json.dumps({"id": mid, "parche": parche, "builds": []}) + "\n"); continue  # vista: no se repite
                tl = get(f"https://{ruta}.api.riotgames.com/lol/match/v5/matches/{mid}/timeline", riot=True, guardar=False)
                bs = fila_ladder(mt, tl, ladder, items) if tl else []
                f.write(json.dumps({"id": mid, "parche": parche, "builds": bs}, ensure_ascii=False) + "\n"); f.flush()
                nuevas += 1
                if nuevas >= partidas: return nuevas
    return nuevas


def agregar_ladder(filas=None, minimo=20, cuota=0.10, validos=None):
    """{«Campeón|POS»: resumen} de FILAS: solo roles con `minimo`+ partidas y `cuota`+ del uso del campeón, marcados
    origen "ladder". Los campeones raros quedan fuera (en la app cae a la página recomendada por Riot)."""
    items, runas, _ = ddragon()
    por, tot = {}, Counter()
    for l in pathlib.Path(filas or FILAS).read_text(encoding="utf-8").splitlines() if pathlib.Path(filas or FILAS).exists() else []:
        try: r = json.loads(l)
        except ValueError: continue
        if validos and r.get("parche") not in validos: continue
        for b in r.get("builds") or []:
            ru = b["runas"]; b["runas"] = (ru[0], ru[1], tuple(ru[2]), *([tuple(ru[3])] if len(ru) > 3 else []))  # JSON → tuplas (Counter)
            por.setdefault(f"{b['champ']}|{b['pos']}", []).append(b); tot[b["champ"]] += 1
    return {k: dict(resumir(bs, items, runas), origen="ladder") for k, bs in sorted(por.items())
            if len(bs) >= minimo and len(bs) / tot[k.split("|")[0]] >= cuota}


TIERS = (("S", 0.10), ("A", 0.25), ("B", 0.35))  # cuota de los campeones del rol en cada tier, de arriba abajo
TIER_MIN_PARCHE, TIER_MIN_ROL = 300, 5  # partidas para que un parche sea «el actual»; campeones del rol para armar tiers
_VER = lambda p: tuple(int(x) for x in p.split(".") if x.isdigit())


def _tiers(por, minimo, k):
    """{pos: [fila]} de un parche: WR bayesiano encogido al WR medio del rol, ordenado, con su tier (S, A, B o None).
    Un empate en el corte queda en el tier de arriba."""
    out = {}
    for pos, cs in por.items():
        n_rol, w_rol = sum(n for n, _ in cs.values()), sum(w for _, w in cs.values())
        p0 = w_rol / n_rol if n_rol else 0.5
        fs = sorted((dict(c=c, n=n, wr=w / n, wrb=(w + k * p0) / (n + k)) for c, (n, w) in cs.items() if n >= minimo), key=lambda f: (-f["wrb"], f["c"]))
        cortes, acum = [], 0
        for i, (t, q) in enumerate(TIERS):
            acum += max(1, round(q * len(fs))) if i == 0 else round(q * len(fs)); cortes.append((acum, t))
        for i, f in enumerate(fs):
            f["t"] = fs[i - 1]["t"] if i and f["wrb"] == fs[i - 1]["wrb"] and fs[i - 1]["t"] else next((t for c, t in cortes if i < c), None)
        out[pos] = fs
    return out


def tier(filas=None, minimo=40, k=200):
    """La tier list por parche (Master+ de FILAS), {«Tier|POS»: {parche, anterior, partidas, partidas_ant, fecha, destacado,
    campeones: [{c, wr, wrb, pr, n, t, antes}], aviso}}. «Actual» = el último parche con TIER_MIN_PARCHE+ partidas; «anterior»,
    el previo con datos. antes = el tier en el anterior («-» si no llegó a B, None = NEW: no estaba o tenía < minimo).
    Sin clave «n» arriba: companion_gui.rivales_linea lee las «X|POS» con «n» como campeones."""
    f = pathlib.Path(filas or FILAS)
    if not f.exists(): return {}
    por, partidas = {}, Counter()  # parche → pos → campeón → [n, victorias]
    for l in f.read_text(encoding="utf-8").splitlines():
        try: r = json.loads(l)
        except ValueError: continue
        if not r.get("builds") or not _VER(str(r.get("parche") or "")): continue
        partidas[r["parche"]] += 1
        for b in r["builds"]:
            x = por.setdefault(r["parche"], {}).setdefault(b["pos"], {}).setdefault(b["champ"], [0, 0]); x[0] += 1; x[1] += bool(b["win"])
    ps = sorted(partidas, key=_VER)
    actual = next((p for p in reversed(ps) if partidas[p] >= TIER_MIN_PARCHE), None)
    if not actual: return {}
    anterior = next((p for p in reversed(ps) if _VER(p) < _VER(actual)), None)
    hoy, antes = _tiers(por[actual], minimo, k), _tiers(por.get(anterior) or {}, minimo, k)
    fecha, orden, out = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d"), {"S": 3, "A": 2, "B": 1, "-": 0}, {}
    for pos, fs in hoy.items():
        prev = {x["c"]: x["t"] or "-" for x in antes.get(pos, [])}
        cs = [dict(c=x["c"], wr=round(x["wr"], 3), wrb=round(x["wrb"], 3), pr=round(x["n"] / partidas[actual], 3), n=x["n"], t=x["t"], antes=prev.get(x["c"]))
              for x in fs if x["t"]]
        blob = dict(parche=actual, anterior=anterior, partidas=partidas[actual], partidas_ant=partidas.get(anterior, 0), fecha=fecha, destacado=None, campeones=[], aviso=None)
        if len(fs) < TIER_MIN_ROL:
            blob["aviso"] = f"Pocas partidas de este rol en {actual} ({len(fs)} campeones con {minimo}+): aún sin tiers."
        else:
            blob["campeones"] = cs
            sube = max((x for x in cs if x["t"] == "S" and x["antes"] != "S"), key=lambda x: (x["antes"] is not None, -orden.get(x["antes"], 0), x["wrb"]), default=None) \
                if anterior else None  # el que más sube a S; uno NEW, solo si ninguno sube
            d = sube or cs[0]
            como = "nuevo en S" if d["antes"] is None and anterior else f"de {d['antes'].replace('-', 'fuera')} a S" if d is sube else "en S"
            blob["destacado"] = dict(c=d["c"], texto=f"{d['c']}: {como} en {actual} · {d['wr']:.0%} en {d['n']} partidas Master+")
        out[f"Tier|{pos}"] = blob
    return out


def mezclar(nuevas, pisar_onetricks=False):
    """Mezcla en builds.json sin borrar lo demás; las de onetricks (`jugadores`, de --pool) mandan sobre las del ladder."""
    f = META / "builds.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    n = 0
    for k, v in nuevas.items():
        if not pisar_onetricks and (d.get(k) or {}).get("jugadores"): continue
        d[k] = v; n += 1
    META.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); tmp.replace(f)
    return n


def tuyas(nombre, pos=None):
    """[(match, timeline, puuid)] de tus partidas en datos/raw con ese campeón (y rol), sin remakes."""
    yo = json.loads((RAW / "perfil.json").read_text())["account"]["puuid"]
    out = []
    for f in sorted(RAW.glob("*_*.json")):
        if not (m := score.cargar_partida(f)): continue
        p = next((x for x in m["info"]["participants"] if x["puuid"] == yo), None)
        tf = RAW / "timeline" / f.name
        if p and p["championName"] == nombre and (not pos or p["teamPosition"] == pos) and m["info"]["gameDuration"] >= 300 and tf.exists():
            out.append((m, json.loads(tf.read_text()), yo))
    return out


def wilson(k, n, z=1.96):  # misma que draft.py
    if not n: return (0, 0)
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0, c - h), min(1, c + h))


def wr(bs):
    if not bs: return "-"
    k = sum(b["win"] for b in bs); lo, hi = wilson(k, len(bs))
    return f"{k}/{len(bs)} = {k / len(bs):.0%} ({lo:.0%}–{hi:.0%})"


def por_primer(bs, items, minimo=5):
    """[(nombre del primer legendario, [builds])] con `minimo`+ partidas, de más a menos jugado (sin key: solo las tuyas)."""
    g = {}
    for b in bs:
        if b["core"]: g.setdefault(b["core"][0], []).append(b)
    return [(items.get(i, {}).get("name", i), v) for i, v in sorted(g.items(), key=lambda x: -len(x[1])) if len(v) >= minimo]


CLASE = dict(Mage="magos", Assassin="asesinos", Fighter="luchadores", Tank="tanques", Marksman="tiradores", Support="soportes")


def por_clase(bs, items, clase, minimo=5):
    """(clase más común de tu rival de línea, por_primer de esas partidas) si 2+ primeros ítems llegan a `minimo` en ella;
    si no, None. Compara ítems contra el mismo tipo de rival: quita parte de la confusión de matchup."""
    cl = Counter(clase.get(b.get("rival")) for b in bs if clase.get(b.get("rival")))
    if not cl: return None
    c = cl.most_common(1)[0][0]
    pp = por_primer([b for b in bs if clase.get(b.get("rival")) == c], items, minimo)
    return (c, pp) if len(pp) >= 2 else None


def informe(campeon, pos=None):
    """(texto markdown, resumen de los mejores o None, el tuyo o None)."""
    items, runas, champs = ddragon()
    if norm(campeon) not in champs: return f"Campeón desconocido: {campeon}", None, None
    nombre, cid, *_ = champs[norm(campeon)]
    rol = f" {pos}" if pos else ""
    txt = [f"## {nombre}{rol}\n"]
    try:
        top = mejores(cid, nombre, pos)
        jug = sorted({q for *_, q in top})
        rt = resumir([build_de(m, t, u, items) for m, t, u, _ in top], items, runas)
        if rt: rt["jugadores"] = jug
        txt += ["Fuente: Riot API (match-v5 y timeline), " + (", ".join(jug) or "ningún Challenger/GM lo jugó en 14 días") + "\n"]
        txt += [l + "  " for l in lineas(rt, "Los mejores")]
    except (SinKey, urllib.error.URLError) as e:  # 429 sostenido o sin red: sale tu parte, el pool sigue
        rt = None
        cura = "con una key nueva" if isinstance(e, SinKey) else "en unos minutos (límite de Riot o sin red)"
        txt += [f"Los mejores: sin datos ({e}). Corre `builds.py {nombre}` otra vez {cura}.\n"]
    mias = [build_de(m, t, u, items) for m, t, u in tuyas(nombre, pos)]
    tu = resumir(mias, items, runas)
    txt += [""] + [l + "  " for l in lineas(tu, "Tú")]
    if (pp := por_primer(mias, items)):
        txt += ["", "Tu WR por primer ítem (5+ partidas; pista, no causa): " + "; ".join(f"{nm} {wr(bs)}" for nm, bs in pp) + "."]
        clase = {v[0]: v[2] for v in champs.values() if len(v) > 2}
        if (pc := por_clase(mias, items, clase)):
            txt += [f"Solo contra {CLASE.get(pc[0], pc[0])} (tu rival más común, para quitar parte del matchup): "
                    + "; ".join(f"{nm} {wr(bs)}" for nm, bs in pc[1]) + "."]
    if rt and mias and rt["core"]:
        uno = rt["core"][0][2]
        si = [b for b in mias if b["core"][:1] == [uno]]; no = [b for b in mias if b["core"][:1] != [uno]]
        rt["primer"] = dict(item=rt["core"][0][0], si=[sum(b["win"] for b in si), len(si)], no=[sum(b["win"] for b in no), len(no)])
        txt += ["", f"Tu WR con {rt['core'][0][0]} de primer ítem (como los mejores): {wr(si)}; con otro: {wr(no)}. "
                    "Si los intervalos se cruzan, es pista, no hecho (y aun sin cruzarse, no prueba que el ítem cause la victoria)."]
    return "\n".join(txt) + "\n", rt, tu


def pool(minimo=10):
    """[(campeón, rol más jugado)] con `minimo`+ partidas tuyas en datos/raw."""
    yo = json.loads((RAW / "perfil.json").read_text())["account"]["puuid"]
    c = Counter()
    for f in RAW.glob("*_*.json"):
        p = next((x for x in (score.cargar_partida(f) or {"info": {"participants": []}})["info"]["participants"] if x["puuid"] == yo), None)
        if p: c[(p["championName"], p["teamPosition"])] += 1
    tot = Counter()
    for (ch, _), v in c.items(): tot[ch] += v
    return [(ch, max((r for (x, r) in c if x == ch), key=lambda r: c[(ch, r)])) for ch, v in tot.most_common() if v >= minimo]


def guardar_tuyas(minimo=10):
    """«Tu build» sin key: tu build por campeón (10+ partidas, con timeline) desde datos/raw, mezclada en builds.json sin
    borrar las de los mejores. Devuelve cuántas guardó. La corre la app al ver partidas nuevas."""
    items, runas, _ = ddragon()
    f = META / "builds.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    n = 0
    for ch, pos in pool(minimo):
        tu = resumir([build_de(m, t, u, items) for m, t, u in tuyas(ch, pos)], items, runas, minimo_estilo=10)
        if tu: d[f"{ch}|{pos}|tu"] = tu; n += 1
    if n:
        META.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); tmp.replace(f)
    return n


def _backend(metodo, ruta, cuerpo=None):
    import companion
    return companion.backend(metodo, ruta, cuerpo, BASE)


def subir():
    """Admin: sube las builds de los mejores (no «tu build») de builds.json al backend. Devuelve cuántas."""
    try: d = json.loads((META / "builds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): return 0
    mejores = {k: v for k, v in d.items() if k.count("|") == 1 and v}
    ks = sorted(mejores)
    for i in range(0, len(ks), 30):  # el Worker corta en 64 KB por petición (~2 KB por build con sus estilos)
        _backend("PUT", "/v1/builds", {k: mejores[k] for k in ks[i:i + 30]})
    return len(mejores)


def bajar():
    """Las builds de los mejores que subió el admin, mezcladas en builds.json sin pisar las que ya calculaste tú
    con tu key; así un amigo sin key también las ve en champ select. Devuelve cuántas bajó; un fallo no tumba nada."""
    f = META / "builds.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    try:
        lista = _backend("GET", "/v1/builds/_todas") or []  # todas en una consulta (antes, una por clave)
        bajadas = d.get("_bajadas") or {}  # clave → ts de la versión bajada
        n = 0
        for b in lista:
            k = b.get("clave", "")
            if k in d and k not in bajadas or bajadas.get(k, -1) >= (b.get("ts") or 0): continue  # la propia o ya al día
            if b.get("datos"): d[k] = b["datos"]; bajadas[k] = b.get("ts") or 0; n += 1
    except (OSError, ValueError, urllib.error.URLError): return 0
    if n:
        d["_bajadas"] = bajadas
        META.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp"); tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8"); tmp.replace(f)
    return n


def guardado_dict(campeon, pos):
    """La build que dejó `--pool` (sin red) como dict para la GUI: el resumen de `resumir` más `fuente` ("mejores" o "tu")
    y, en la de los mejores, `primer` = {item, si: [V, n], no: [V, n]} (tu récord con su primer ítem y con otro); o None."""
    f = META / "builds.json"
    try: d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): return None  # sin archivo o cortado: champ select sigue sin build
    for k, fuente in ((f"{campeon}|{pos}", "mejores"), (f"{campeon}|{pos}|tu", "tu")):
        if d.get(k): return dict(d[k], fuente=fuente)
    return None


def guardado(campeon, pos):
    """Las 3 líneas de esa build (la de los mejores; sin ella, la tuya), más una con tu WR con su primer ítem si la hay; o []."""
    r = guardado_dict(campeon, pos)
    if not r: return []
    ls = lineas(r, "Los mejores" if r["fuente"] == "mejores" else "Tu build (aún sin la de los mejores)")
    p = r.get("primer")
    if p and p["si"][1] and p["no"][1]:
        rec = lambda k, n: f"{k}/{n} = {k / n:.0%} ({wilson(k, n)[0]:.0%}–{wilson(k, n)[1]:.0%})"
        ls.append(f"  Tú con {p['item']} primero: {rec(*p['si'])}; con otro: {rec(*p['no'])} (pista, no causa)")
    return ls


if __name__ == "__main__":
    if len(sys.argv) < 2: sys.exit(__doc__)
    if sys.argv[1] == "--subir":
        try: print(f"Listo: {subir()} builds subidas al backend.")
        except urllib.error.HTTPError as e: sys.exit("El backend no aceptó las builds" + (" (solo el admin puede subirlas)." if e.code == 403 else f" ({e.code})."))
    elif sys.argv[1] == "--ladder":  # admin, de noche: builds Master+ de todos los campeones (luego --subir)
        n = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
        try: print(f"{rastrear_ladder(n)} partidas nuevas.")
        except SinKey as e: print(f"Se cortó: {e}. Renueva la key y repite: sigue donde quedó.")
        except KeyboardInterrupt: print("Cortado: sigue donde quedó la próxima vez.")
        print(f"Listo: {mezclar(agregar_ladder())} builds del ladder en builds.json. Súbelas con builds.py --subir.")
        print(f"Tier list: {mezclar(tier())} roles en builds.json (suben con las builds).")
    elif sys.argv[1] == "--pool":
        partes, guarda = [f"# Builds de los mejores contra la tuya ({datetime.now():%Y-%m-%d})\n"], {}
        for ch, pos in pool():
            t, rt, tu = informe(ch, pos); partes.append(t)
            if rt: guarda[f"{ch}|{pos}"] = rt
            if tu: guarda[f"{ch}|{pos}|tu"] = tu
        if guarda: mezclar(guarda, pisar_onetricks=True)  # sin borrar las del ladder ni _bajadas
        out = BASE / "datos" / f"analisis-builds-{datetime.now():%Y-%m-%d}.md"
        out.write_text("\n".join(partes), encoding="utf-8")
        print("\n".join(partes)); print(f"→ {out.relative_to(BASE)}")
    else:
        rol = sys.argv[2].lower() if len(sys.argv) > 2 else None
        if rol and rol not in ROLES: sys.exit(f"Rol desconocido: {rol}. Usa: {', '.join(ROLES)}")
        print(informe(sys.argv[1], ROLES.get(rol))[0])
