"""Patch notes: cuando sale un parche, lo que te afecta (tus campeones, tus rivales frecuentes y los ítems de tus builds),
con el enlace a las notas completas de Riot. Lee la página pública de notas en español (leagueoflegends.com, robots.txt:
Allow /) una vez por parche y guarda solo nombre, una línea de contexto y hasta dos cambios: nunca la nota entera.
Si Riot cambia el HTML, queda «Parche X: ver notas» con el enlace, sin errores.
  python scripts/parche.py   imprime lo que te afecta del último parche"""
import html, json, re, sys, time, urllib.parse, urllib.request

import builds

SITIO = "https://www.leagueoflegends.com"
TAGS = SITIO + "/es-mx/news/tags/patch-notes/"
CACHE = builds.META / "cache"
SEIS_H = 6 * 3600
SECCIONES = {"patch-champions": "campeones", "patch-items": "objetos"}


def texto(h):
    """Texto plano de un trozo de HTML (sin etiquetas, entidades resueltas, espacios juntos)."""
    return re.sub(r"\s+([:,.])", r"\1", re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h)))).strip()


def enlace(pagina):
    """El enlace (absoluto) a la nota de parche más nueva en la página de la etiqueta, o None."""
    m = re.search(r'href="(/es-mx/news/game-updates/[^"]*patch-(\d+)-(\d+)-notes/?)"', pagina)
    return (SITIO + m.group(1), f"{m.group(2)}.{m.group(3)}") if m else None


def notas(pagina):
    """[{nombre, seccion, contexto, detalle}] de cada bloque de cambio (campeón, objeto u otro) de la nota.
    seccion: campeones | objetos | otros, según el último <h2 id="patch-…"> antes del bloque. [] si no se entiende."""
    out, seccion = [], "otros"
    trozos = re.split(r'(<h2 id="patch-[^"]*"|<div class="patch-change-block)', pagina)
    for i in range(1, len(trozos) - 1, 2):
        marca, cuerpo = trozos[i], trozos[i + 1]
        if marca.startswith("<h2"): seccion = SECCIONES.get(marca[8:-1], "otros"); continue
        t = re.search(r'<h3 class="change-title"[^>]*>(.*?)</h3>', cuerpo, re.S)
        if not t or not (nombre := texto(t.group(1))): continue
        c = re.search(r'<blockquote class="blockquote context">(.*?)</blockquote>', cuerpo, re.S)
        contexto = re.split(r"(?<=[.!?])\s", texto(c.group(1)))[0] if c else ""
        detalle = [texto(li) for li in re.findall(r"<li>(.*?)</li>", cuerpo, re.S)][:2]
        out.append({"nombre": nombre, "seccion": seccion, "contexto": contexto[:220], "detalle": [d[:160] for d in detalle]})
    return out


def relevantes(cambios, campeones=(), rivales=(), items=()):
    """Los cambios que te afectan, con el motivo: tu campeón, tu rival frecuente o un ítem de tus builds (nombres en español)."""
    n = builds.norm; mios, suyos, its = {n(x) for x in campeones}, {n(x) for x in rivales}, {n(x) for x in items}
    out = []
    for c in cambios:
        k = n(c["nombre"])
        por = (("tu campeón" if k in mios else "tu rival frecuente" if k in suyos else None) if c["seccion"] == "campeones"
               else "ítem de tus builds" if c["seccion"] == "objetos" and k in its else None)  # «otros» (errores, modos, aspectos): no
        if por: out.append({**c, "por": por})
    return out


def _bajar(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "racha", "Accept-Language": "es-MX"}), timeout=20) as r:
        return r.read(3 * 2**20).decode("utf-8", "replace")  # una nota pesa ~300 KB


def ultimo(ahora=None):
    """{parche, url, cambios} del parche más nuevo, de la caché si ya se leyó; None sin red la primera vez.
    La página de la etiqueta se mira a lo más cada 6 h; cada nota se lee una sola vez."""
    ahora = ahora or time.time(); CACHE.mkdir(parents=True, exist_ok=True)
    marca = CACHE / "parche-ultimo.json"
    try: u = json.loads(marca.read_text(encoding="utf-8"))
    except (OSError, ValueError): u = None
    if not u or ahora - u.get("t", 0) > SEIS_H:
        try:
            if (e := enlace(_bajar(TAGS))): u = {"url": e[0], "parche": e[1], "t": ahora}; marca.write_text(json.dumps(u), encoding="utf-8")
        except (OSError, ValueError): pass  # sin red: lo último que se supo
    if not u: return None
    f = CACHE / f"parche-{u['parche']}.json"
    try: return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError): pass
    try: d = {"parche": u["parche"], "url": u["url"], "cambios": notas(_bajar(u["url"]))}
    except (OSError, ValueError): return {"parche": u["parche"], "url": u["url"], "cambios": []}  # se reintenta la próxima vez
    if d["cambios"]: f.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")  # HTML que no se entiende: no se guarda vacío
    return d


def intereses(pool, rivales, cores):
    """(campeones, rivales, ítems) en español a partir de ids de la API: pool y rivales (championName) y cores (ids de ítem)."""
    nombres = {builds.norm(i): n for i, n in builds.campeones()}
    items = builds.ddragon()[0]
    es = lambda xs: [nombres.get(builds.norm(x), x) for x in xs]
    return es(pool), es(rivales), [(items.get(str(i)) or {}).get("name") or str(i) for i in cores]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    d = ultimo()
    if not d: sys.exit("Sin red y sin nada guardado.")
    print(f"Parche {d['parche']}: {len(d['cambios'])} cambios · {d['url']}")
    for c in d["cambios"]: print(f"  [{c['seccion']}] {c['nombre']}: {c['contexto']}")
