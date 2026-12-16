"""Companion con UI web local (diseño del canvas): el mismo trabajador que companion_gui.py (solo lectura del cliente),
servido en 127.0.0.1 y abierto como app de Edge (o en el navegador por defecto).
Uso:
  python scripts/companion_web.py            sondea el cliente cada 3 s
  python scripts/companion_web.py --demo     champ select con datos de ejemplo (sin cliente)
  python scripts/companion_web.py --no-abrir no abre ventana (para pruebas)
  python scripts/companion_web.py --fondo    en segundo plano (arranca con Windows): abre la ventana sola al abrir el cliente de LoL
Sin --fondo, desde el código, el servidor se cierra solo si la ventana deja de preguntar 60 s (el .exe instalado sigue en segundo plano). Si ya hay un HTC abierto, abre su ventana y sale."""
import ventana  # noqa: E402
import html, http.server, json, os, pathlib, queue, re, subprocess, sys, threading, time, urllib.parse, urllib.request, webbrowser

import companion_gui as gui  # noqa: E402  (trae REPO, sys.path del .exe y el trabajador)
from companion_gui import companion

WEB = gui.REPO / "scripts" / "web"
if not WEB.exists(): WEB = pathlib.Path(getattr(sys, "_MEIPASS", "")) / "web"  # el .exe lejos del repo usa la copia empaquetada
IMG = gui.REPO / "datos" / "meta" / "ddragon" / "img"
LOCK = threading.Lock()
ESTADO = {"fase": "inicio", "perfil": gui.perfil(), "draft": None, "meta": None, "fin": None, "revision": None,
          "aviso": None, "avisos": [], "espera": None, "rango": None, "cuenta": None, "crono": None, "tablero": None, "mi_pick": None, "lobby": None, "comentario": None, "mover_franja": False, "al_dia": None, "ajustes": gui.ajustes(), "descarga": None, "nueva": None, "previa": None, "ultima": None, "nube": None, "plataforma": None, "conectado": companion.acceso(gui.REPO) is not None, "icono": None, "region": None, "cliente": None, "rendimiento": None, "pos": None, "autoarranque": None, "admin": None, "grupo": None, "pantalla_completa": None, "coach": gui.coach(), "reporte": None, "invitacion": None, "v": 0}
VERSION = "0.34.0"  # HTC; también invalida la caché de rendimiento
ESTADO["version"] = VERSION  # la página se recarga si cambia (Racha se actualizó con la ventana abierta)
VIVO = [time.time()]  # último GET de la ventana
URL, FONDO = [None], [False]
PUERTO = gui.REPO / "datos" / "cache" / "htc.port"  # el HTC que ya corre: otro arranque abre su ventana en vez de duplicarse


def draft_json(pos, recs):
    """Lo que la página necesita de recomendaciones(): sin las listas de partidas (vs/en), con el récord y los renglones de lineas_ficha."""
    out = []
    for r, d in recs:
        if not d: out.append({"rival": r, "conocido": False}); continue
        vs = d.get("vs") or []
        cuidado, counters = gui.lineas_ficha(d.get("ficha"))
        out.append({"rival": r, **{k: v for k, v in d.items() if k not in ("vs", "en")}, "v": sum(g["win"] for g in vs), "n": len(vs),
                    "lineas": {"cuidado": cuidado, "counters": counters}})
    return {"pos": pos, "recs": out}


def mi_pick(tab, draft=None):
    """{champ, pos, fijo, rival, build, matchup} de tu campeón en un draft (no ARAM: llega sin acciones), o None.
    En hover (fijo False) ya se pueden poner sus runas; la ventana sube solo al fijar (poner_pick).
    Solo relee disco si cambió campeón, rol, fijado o rival respecto a ESTADO["mi_pick"]."""
    if not (tab or {}).get("draft"): return None
    yo = next((p for p in tab.get("mio") or [] if p.get("yo") and p.get("campeon")), None)
    if not yo: return None
    pos = yo.get("pos") or ESTADO.get("pos") or "MIDDLE"  # normales a ciegas: sin rol, mid como draft.py
    recs = (draft or {}).get("recs") or []
    rival = recs[0].get("rival") if len(recs) == 1 else None  # rival de línea solo si es uno
    ant = ESTADO.get("mi_pick") or {}
    fijo = bool(yo.get("fijo"))
    if (ant.get("champ"), ant.get("pos"), ant.get("fijo"), ant.get("rival")) == (yo["campeon"], pos, fijo, rival) and ant.get("build"): return ant  # sin build: se reintenta
    mu = None
    if rival:
        try: import matchups; mu = matchups.para_ficha(yo["campeon"], pos, rival)
        except Exception: mu = None  # sin datos de matchup: la build general
    b = build_para(yo["campeon"], pos)
    pg = (mu or {}).get("pagina") if isinstance((mu or {}).get("pagina"), dict) else {}
    pb = (b or {}).get("pagina_ids") if isinstance(b, dict) and isinstance(b.get("pagina_ids"), list) else []
    ids = list(pg.get("selectedPerkIds") or [])[:6] or pb[2:8]
    arb = [pg.get("primaryStyleId"), pg.get("subStyleId")] if pg.get("selectedPerkIds") else pb[:2]
    return {"champ": yo["campeon"], "pos": pos, "fijo": fijo, "rival": rival, "build": b,
            "matchup": {"runa": mu["runa"], "n": mu["n"], "estilos": mu.get("estilos") or []} if mu and mu.get("pagina") and mu.get("runa") else None,
            **explicar_runas(ids, arb, yo["campeon"], pos, rival)}


def explicar_runas(ids, arboles, champ, pos, rival):
    """{runas: [{id, nombre, corto}], plan: [frases]} de la página que se muestra. El plan sale solo de datos: qué hace cada
    árbol (el cliente), la runa clave (texto de Riot), la ventana de nivel del matchup Master+ y tus partidas contra el rival."""
    try: import builds; info = builds.runas_info()
    except Exception: return {"runas": [], "plan": []}  # sin Data Dragon: la tarjeta de siempre
    rs = [{"id": i, "nombre": info[i]["nombre"], "corto": info[i]["corto"]} for i in ids or [] if isinstance(i, int) and i in info]
    plan = []
    a1, a2 = (info.get(a) if isinstance(a, int) else None for a in (list(arboles or []) + [None, None])[:2])
    if a1: plan.append(f"{a1['nombre']} ({a1['corto']})" + (f" con {a2['nombre']} ({a2['corto']})." if a2 else "."))
    if rs: plan.append(f"{rs[0]['nombre']}: {rs[0]['corto']}")
    if rival:
        try: import matchups; m = matchups.vivo(champ, pos, rival)
        except Exception: m = None
        vs = [v for v in (m or {}).get("ventanas") or [] if v.get("lado")]
        tuyas = [v["nom"] for v in vs if v["lado"] == "tu"]; suyas = [v["nom"] for v in vs if v["lado"] == "el"]
        if tuyas or suyas:
            plan.append("En Master+ (" + str(m["n"]) + " partidas), " + " y ".join(
                ([f"tu ventana es el nivel {', '.join(tuyas)}"] if tuyas else []) + ([f"la de {rival} el nivel {', '.join(suyas)}"] if suyas else [])) + ".")
        try:
            import draft; h = draft.historial(champ, pos, rival)["vs"]
            if h[1]: plan.append(f"Tú vas {h[0]}-{h[1] - h[0]} con {champ} contra {rival}.")
        except Exception: pass
    return {"runas": rs, "plan": plan}


def build_para(champ, pos):
    """La build guardada (los mejores o la tuya) y, sin ella, la página recomendada por el cliente (fuente "riot", sin WR)."""
    import builds
    if (b := builds.guardado_dict(champ, pos)): return b
    try:
        _, runas, cs = builds.ddragon()
        r = companion.runas_recomendadas(cs[builds.norm(champ)][1], pos)
    except Exception: return None  # sin Data Dragon o sin cliente: el mensaje de «sin build»
    return {"fuente": "riot", "runa": [runas.get(r["keystone"]) or str(r["keystone"]), None], "pagina_ids": r["pagina_ids"]} if r else None


def poner_pick(mp):
    """Lo que cambia en ESTADO; al fijar (o cambiar de campeón o rol ya fijado) con runas que mostrar, Racha al frente sin foco
    y, con «Poner runas solas al fijar», sus runas (auto_runas). El hover y la llegada del rival solo actualizan la tarjeta."""
    ant = ESTADO.get("mi_pick") or {}
    if mp and mp["fijo"] and (mp["champ"], mp["pos"], True) != (ant.get("champ"), ant.get("pos"), ant.get("fijo")) and ((mp["build"] or {}).get("pagina_ids") or mp["matchup"]):
        import anclar
        if not anclar.PANEL.vivo(): threading.Thread(target=abrir, args=(URL[0], False), daemon=True).start()  # con el panel junto al cliente, no hace falta
        if ESTADO["ajustes"].get("runas_solas", False): threading.Thread(target=auto_runas, args=(mp,), daemon=True).start()
    return {} if mp is ant or (mp is None and not ant) else {"mi_pick": mp}


RUNAS = {"inicio": None, "puesta": None, "hechos": set()}  # por selección: tu página al entrar, la que puso Racha, campeones ya hechos
ELEGIDAS = gui.REPO / "datos" / "cache" / "runas-elegidas.json"  # {«Campeón|POS»: id del estilo} que elegiste la última vez


def firma_runas(p):
    """Lo que identifica una página de runas (estilos y las 9 runas), sin nombre ni id; None si no es una página."""
    return (p.get("primaryStyleId"), p.get("subStyleId"), tuple(p.get("selectedPerkIds") or [])) if isinstance(p, dict) else None


def leer_inicio():
    """Al entrar a la selección: tu página de runas actual. Si no se puede leer, inicio queda None y esta vez no se ponen solas."""
    try: RUNAS["inicio"] = firma_runas(companion.lcu("/lol-perks/v1/currentpage"))
    except Exception: RUNAS["inicio"] = None


def elegidas(champ=None, pos=None, estilo=None):
    """Lee {«Campeón|POS»: estilo} o, con estilo, guarda tu elección (un fallo de disco no tumba nada)."""
    try: d = json.loads(ELEGIDAS.read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    d = d if isinstance(d, dict) else {}
    if estilo:
        d[f"{champ}|{pos}"] = estilo
        try: ELEGIDAS.parent.mkdir(parents=True, exist_ok=True); ELEGIDAS.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        except OSError: pass
    return d


def runas_de(mp, estilo=None):
    """(nombre de la página, página LCU, estilo) para tu pick. Con estilo: ese (del matchup o de la build), o None. Sin él:
    el que elegiste la última vez > el mejor contra tu rival > el mejor de la build > la página de la build.
    Nunca la recomendada por Riot (sin datos de WR). None sin nada que poner."""
    b, mu = mp.get("build") or {}, mp.get("matchup") or {}
    if b.get("fuente") == "riot": b = {}
    cands = [(e, True) for e in mu.get("estilos") or [] if e.get("pagina_ids")] + [(e, False) for e in b.get("estilos") or [] if e.get("pagina_ids")]
    quiero = estilo or elegidas().get(f"{mp['champ']}|{mp['pos']}")
    e, vs = next(((e, v) for e, v in cands if e["id"] == quiero), None) or (cands[0] if cands and not estilo else (None, False))
    nom = mp["champ"] + (f" vs {mp['rival']}" if vs and mp.get("rival") else "")
    if e: return nom, e["pagina_ids"], e["id"]
    return (nom, b["pagina_ids"], None) if b.get("pagina_ids") and not estilo else None


def auto_runas(mp, leer=None):
    """Al fijar: pone sola la página de runas, una vez por campeón en esta selección, solo en la página de Racha o en un
    espacio libre (nunca en la tuya) y solo si no cambiaste tus runas desde que entraste (o desde que Racha las puso).
    El resultado va a ESTADO["runas_auto"] para la tarjeta."""
    leer = leer or companion.lcu
    k = f"{mp['champ']}|{mp['pos']}"
    with LOCK:
        if k in RUNAS["hechos"]: return
        RUNAS["hechos"].add(k)
    def dejar(msg, estilo=None):
        with LOCK: ESTADO.update(runas_auto={"mensaje": msg, "estilo": estilo}, v=ESTADO["v"] + 1)
    if RUNAS["inicio"] is None: return  # no se pudo leer tu página al entrar: esta vez no
    if ((((leer("/lol-gameflow/v1/session") or {}).get("gameData") or {}).get("queue") or {}).get("gameMode")) == "ARAM": return
    if firma_runas(leer("/lol-perks/v1/currentpage")) not in (RUNAS["inicio"], RUNAS["puesta"]): return dejar("No toqué tus runas: las cambiaste tú.")
    if not (x := runas_de(mp)): return
    nom, pag, estilo = x
    ok, msg = companion.importar_runas(nom, pag, solo_racha=True)
    if ok: RUNAS["puesta"] = firma_runas(pag); msg = "Racha puso tus runas al fijar."
    dejar(msg, estilo if ok else None)


SIRVIO = {"si": 0, "no": 0, "no_vi": 0}  # «¿te sirvieron los avisos?» : contadores para el ping opt-in, sin identidad
AVISO_ENTRE, AVISO_MAX = 90, 6  # F1: separación mínima entre avisos en la franja y tope por partida


def franja_libre(previos, ahora):
    """¿Puede salir otro aviso en la franja? Como mucho AVISO_MAX por partida y AVISO_ENTRE s desde el último que salió."""
    salidos = [a["franja"] for a in previos if a.get("franja")]
    return len(salidos) < AVISO_MAX and (not salidos or ahora - max(salidos) >= AVISO_ENTRE)


GUION = [False]  # hay un hilo armando el guion de Sombra


def armar_guion(campeon, rival, pos):
    """El guion de Sombra para esta partida (guion.py), con tu regla de hoy y tu racha; a ESTADO["guion"]."""
    try:
        import guion
        rh = (((ESTADO.get("rendimiento") or {}).get("vistas") or {}).get("regla_hoy")) or None
        V = ((ESTADO.get("rendimiento") or {}).get("vistas") or {})
        er = {"ciclo": V.get("ciclo_errores"), "tipos": (V.get("errores") or {}).get("tipos")}  # Fase 7: tus errores vigilados
        g = guion.armar(campeon, rival, pos or "MIDDLE", regla=rh, racha=(rh or {}).get("racha", 0), errores=er) if not gui.ajeno(gui.CUENTA[0]) else None  # tu otra cuenta usa su propio historial; uno ajeno, no
    except Exception as x: g = None; gui.registrar_franja(f"guion: {x!r}")
    if g:  # reglas de este matchup (draft.reglas_rival): dato en partida; un historial ajeno no arma guion
        try: import draft, matchups; g["contra"] = draft.reglas_rival(campeon, pos or "MIDDLE", rival, matchups.vivo(campeon, pos or "MIDDLE", rival) if rival else None)
        except Exception: g["contra"] = None
    g = g or {"campeon": campeon, "rival": rival, "pos": pos}
    with LOCK: ESTADO.update(guion=g, v=ESTADO["v"] + 1); GUION[0] = False


def quizas_guion(campeon, rival, pos):
    """Arma el guion de Sombra en un hilo si falta o cambió el campeón o el rival (al fijar en champ select y al llegar la
    primera foto en partida). Sin rival nuevo se queda el que había."""
    g = ESTADO.get("guion") or {}
    if not campeon or ESTADO["ajustes"].get("franja_estilo") != "sombra" or GUION[0]: return
    if (g.get("campeon"), g.get("rival")) == (campeon, rival or g.get("rival")): return
    GUION[0] = True; threading.Thread(target=armar_guion, args=(campeon, rival, pos), daemon=True).start()


def guardar_salud(d):
    """La salud de la franja (latencia foto → pantalla, CPU y RAM de su proceso), un renglón por cada 30 s de partida, un archivo por día."""
    try:
        f = gui.REPO / "datos" / "salud" / f"franja-{time.strftime('%Y%m%d')}.jsonl"; f.parent.mkdir(parents=True, exist_ok=True)
        lim = {k: d.get(k) for k in ("lat_p50", "lat_p95", "cpu", "ram", "n")}
        with f.open("a", encoding="utf-8") as h: h.write(json.dumps({"t": int(time.time()), "sondeo": gui.sondeo(ESTADO["ajustes"]), **lim}) + chr(10))
    except OSError: pass


def anotar(notas, marcas):
    """La franja Sombra manda lo que mostró (o no) y tus marcas: se juntan para la bitácora de la partida."""
    with LOCK:
        sb = ESTADO.get("sombra") or {"notas": [], "marcas": {}}
        ESTADO["sombra"] = {"notas": sb["notas"] + list(notas), "marcas": dict(marcas)}


def cerrar_sombra(r):
    """Al terminar: si cumpliste tu regla, la carta de cierre y la bitácora (a disco y para la revisión)."""
    try:
        import bitacora, momentos
        g, sb = ESTADO.get("guion") or {}, ESTADO.get("sombra") or {"notas": [], "marcas": {}}
        rg = g.get("regla") or {}
        cumplida = r["muertes14_25"] <= rg.get("tope", 2) if rg.get("metrica") in ("muertes", None) and r.get("muertes14_25") is not None else None  # sin regla: el tope de 2 de la franja
        bitacora.guardar(g, sb, sb["notas"], cumplida)
        filas = bitacora.para_revision({"notas": sb["notas"]})
        return {"carta": momentos.carta_fin(sb, cumplida, (rg.get("racha") or 0) + 1 if cumplida and rg.get("metrica") else None), "bitacora": filas}
    except Exception as x: gui.registrar_franja(f"bitácora: {x!r}"); return {}


def feedback_fin(r):
    """Qué hiciste bien, qué no y tu foco (postpartida.feedback) con lo que vio Racha en vivo y tu historial; None con un
    historial ajeno en disco o si algo falla (la línea final sale igual)."""
    try:
        import postpartida, sombra
        if gui.ajeno(gui.CUENTA[0]): return None
        return postpartida.feedback(r.get("medidas"), sombra.series(), r.get("pos"))
    except Exception as x: gui.registrar_franja(f"feedback: {x!r}"); return None


RIVAL_VIVO = [None]  # (campeón, rol, rival) de la última vista Rival armada


def evento(e):
    """Aplica un evento de la cola (los mismos que App.evento de companion_gui) al estado."""
    tipo, s = e[0], {}
    if tipo == "fase":
        s = {"fase": e[1]}
        if FONDO[0] and ESTADO["fase"] in (None, "inicio") and e[1] is not None and not ventana.viva() and time.time() - VIVO[0] > 6:
            abrir(URL[0])  # el cliente acaba de abrir y no hay ventana de Racha
        if ESTADO["fase"] in ("InProgress", "Reconnect") and e[1] not in ("InProgress", "Reconnect"):  # «Tu última partida» = la que acaba de terminar
            threading.Thread(target=vistas_previas, args=(ESTADO.get("rendimiento"),), daemon=True).start()
        if e[1] == "ChampSelect": s.update(tablero=None, mi_pick=None, comentario=None, draft=None, fin=None, meta=None, pos=None, avisos=[], guion=None, runas_auto=None); USADO.add("champ_select")
        if e[1] == "ChampSelect" and ESTADO["ajustes"].get("panel_cliente", True) and URL[0]:  # el panel pegado al cliente (anclar.py)
            import anclar; anclar.PANEL.abrir(URL[0] + "#panel", gui.REPO / "datos" / "edge-panel")
        elif e[1] != "ChampSelect": import anclar; anclar.PANEL.cerrar()  # en partida, nada de Edge abierto de más
        if e[1] == "ChampSelect" and ESTADO["fase"] != "ChampSelect":  # selección nueva: runas solas desde cero
            RUNAS.update(inicio=None, puesta=None, hechos=set()); threading.Thread(target=leer_inicio, daemon=True).start()
        if e[1] == "InProgress" and ESTADO["fase"] not in ("InProgress", "Reconnect"): s["sombra"] = None  # bitácora nueva
        if e[1] in ("ChampSelect", "InProgress"): s["pantalla_completa"] = companion.pantalla_completa()  # la franja no se vería
        if e[1] == "InProgress" and ESTADO["ajustes"].get("overlay", True): USADO.add("overlay")
        if e[1] == "InProgress" and ESTADO["ajustes"].get("overlay", True) and ESTADO["ajustes"].get("franja_estilo") == "sombra": USADO.add("sombra")
        if e[1] == "InProgress" and ESTADO["fase"] not in ("InProgress", "Reconnect"):
            s.update(lobby=None, rival_vivo=None); RIVAL_VIVO[0] = None; threading.Thread(target=armar_lobby, daemon=True).start()
        if e[1] in ("Lobby", "Matchmaking", "ReadyCheck"): s.update(aviso=None, perfil=gui.perfil(ESTADO["rango"], ESTADO["cuenta"]))
    elif tipo == "draft":
        s = {"draft": {**draft_json(e[1], e[2]), "probable": bool(e[3]) if len(e) > 3 else False}}
        s.update(poner_pick(mi_pick(ESTADO.get("tablero"), s["draft"])))  # llegó el rival: runas del matchup, sin volver a traer la ventana
        if (mp := s.get("mi_pick")) and mp.get("fijo"): quizas_guion(mp["champ"], mp.get("rival"), mp.get("pos"))  # la carta de carga
    elif tipo == "meta":  # el mismo gameTime que la foto anterior: juego en pausa (práctica, custom): los timers se congelan
        antes = (ESTADO.get("meta") or {}).get("t")
        pausa = e[1].get("t") is not None and antes is not None and abs(e[1]["t"] - antes) <= companion.TEMBLOR
        s = {"meta": {**e[1], "texto": gui.texto_meta(e[1]), "recibido": time.time(), "pausa": pausa}}  # «recibido»: el overlay descuenta los timers
        if e[1].get("modo") != "ARAM": quizas_guion(e[1].get("campeon"), e[1].get("rival"), e[1].get("pos"))  # el rival real ya se ve en partida
        par = (e[1].get("campeon"), e[1].get("pos"), e[1].get("rival"))
        if all(par) and par != RIVAL_VIVO[0]:  # la vista Rival de la franja: una lectura del disco por matchup
            RIVAL_VIVO[0] = par
            try: import matchups; s["rival_vivo"] = matchups.vivo(*par)
            except Exception: s["rival_vivo"] = None
    elif tipo == "fin":  # el tope de tu coach (F12) también en la línea final; y el ping sale aunque no llegue la revisión de Riot
        tope = ((((ESTADO.get("rendimiento") or {}).get("vistas") or {}).get("regla_hoy")) or {}).get("tope", 2)
        s = {"fin": {**e[1], "texto": companion.linea_fin(e[1], tope)}}
        x = cerrar_sombra(e[1]) if ESTADO.get("sombra") or ESTADO.get("guion") else {}
        s["fin"]["feedback"] = feedback_fin(e[1])
        s["fin"].update(x); s["bitacora"] = x.get("bitacora")  # carta de cierre y bitácora; sin Sombra, nada de la partida anterior
        threading.Thread(target=ping, daemon=True).start()
    elif tipo == "post_espera": s = {"espera": e[1]}
    elif tipo == "revision":  # la foto en vivo (fin, carta y bitácora) se queda junto a la revisión
        s = {"revision": {**e[1], "bitacora": (ESTADO.get("fin") or {}).get("bitacora") or ESTADO.get("bitacora")} if isinstance(e[1], dict) else e[1],
             "espera": None, "perfil": gui.perfil(ESTADO["rango"], ESTADO["cuenta"])}  # «Lo que viste en partida»
        USADO.add("revision"); threading.Thread(target=refrescar, daemon=True).start(); threading.Thread(target=ping, daemon=True).start()
    elif tipo == "rango": s = {"rango": e[1] or ESTADO["rango"]}; s["perfil"] = gui.perfil(s["rango"], ESTADO["cuenta"])
    elif tipo == "cuenta":  # la cuenta con sesión en el cliente: manda sobre perfil.json (un amigo, u otra cuenta en tu PC)
        gui.CUENTA[0] = e[1]
        if gui.usar_cuenta(e[1], e[3] if len(e) > 3 else None):  # otra cuenta: su propia carpeta; se bajan sus últimas 20 del cliente
            s.update(descarga=None, previa=None, ultima=None, rendimiento=None)
        s.update(cuenta=e[1], perfil=gui.perfil(ESTADO["rango"], e[1]), icono=e[2] if len(e) > 2 else None)
        encolar(1, gui.RAW, e[1])  # su historial, lo primero (incremental: si ya está completo, solo lo nuevo)
        if not gui.es_base() and (d := gui.dueno_de(gui.BASE)) and not (gui.BASE / "historial.json").exists():
            encolar(2, gui.BASE, d)  # la cuenta dueña de la PC también, aunque ahora juegues con otra
        threading.Thread(target=refrescar, daemon=True).start()  # si el historial en disco es de otra cuenta, se oculta
    elif tipo == "cliente": s = {"cliente": e[1]}
    elif tipo == "region": s = {"region": e[1], **({"plataforma": e[2]} if len(e) > 2 else {})}
    elif tipo == "crono": s = {"crono": e[1]}
    elif tipo == "tablero":
        s = {"tablero": e[1], **poner_pick(mi_pick(e[1], ESTADO.get("draft")))}  # fijaste campeón: Racha al frente con sus runas
        if (mp := s.get("mi_pick")) and mp.get("fijo"): quizas_guion(mp["champ"], mp.get("rival"), mp.get("pos"))  # la carta de carga
    elif tipo == "comentario": s = {"comentario": e[1]}
    elif tipo == "aviso":  # F8: los consejos de la partida se guardan todos (el nuevo ya no borra al anterior)
        s = {"aviso": e[1]}
        if e[1].get("tipo") == "consejo":
            if e[1].get("corto") and franja_libre(ESTADO.get("avisos") or [], time.time()):  # F1: a la franja, sin saturarla
                s["aviso"] = {**e[1], "franja": time.time()}
            s["avisos"] = (ESTADO.get("avisos") or []) + [s["aviso"]]
    elif tipo == "lobby": s = {"lobby": [{k: v for k, v in j.items() if k != "puuid"} for j in e[1]]}  # sin puuid en la página
    elif tipo == "bajar": encolar(0, gui.RAW, gui.CUENTA[0], e[1])  # la partida recién terminada, si el cliente no la dio
    elif tipo == "pos": s = {"pos": e[1]}  # champ select antes de ver al rival: la ventana Draft
    with LOCK: ESTADO.update(s, v=ESTADO["v"] + 1)


def rendimiento(raw=None):
    """Ventana 2 (Perfil): score.resumen(20) y score.tilt(); None si no hay partidas en disco."""
    import score
    try: r = {"resumen": score.resumen(20, raw), "tilt": score.tilt(raw)}
    except (OSError, ValueError, KeyError, StopIteration): return None
    if raw is None:  # las ventanas nuevas (vistas.py) leen datos/raw de draft.py; con otra carpeta no aplican
        try:
            import vistas; r["vistas"] = vistas.todo(r["resumen"])
            import semanal; r["semana"] = semanal.plan(r["resumen"], r["vistas"])  # «Tu semana» en Perfil
        except Exception: r["vistas"] = None  # sin partidas suficientes draft.py truena al importar: las ventanas dicen «sin datos»
    return r


CACHE = gui.REPO / "datos" / "cache" / "rendimiento.json"


def firma(raw):
    """(n, mtime máx, bytes) de las partidas y timelines, y la fecha de score.py: si cambia algo, la caché ya no vale."""
    fs = [f.stat() for f in pathlib.Path(raw).rglob("*.json")]
    codigo = [(gui.REPO / "scripts" / f).stat().st_mtime_ns if (gui.REPO / "scripts" / f).exists() else 0 for f in ("score.py", "draft.py", "vistas.py", "semanal.py", "postpartida.py")]
    return [len(fs), max((s.st_mtime_ns for s in fs), default=0), sum(s.st_size for s in fs), *codigo]


def rendimiento_rapido(raw=None, cache=None):
    """rendimiento() desde la caché en disco si las partidas no cambiaron (abre al instante); si no, lo calcula y la reescribe."""
    import os
    pedido, raw = raw, pathlib.Path(raw or os.environ.get("DATOS_DIR") or gui.REPO / "datos" / "raw"); cache = pathlib.Path(cache or CACHE)
    try: f = firma(raw)
    except OSError: return rendimiento(pedido)
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if c.get("firma") == f and c.get("version") == VERSION: return c["datos"]
    except (OSError, ValueError, KeyError, AttributeError): pass
    r = rendimiento(pedido)  # pedido, no la ruta resuelta: con None, rendimiento() agrega las vistas
    if r is not None:
        try:  # escritura atómica: dos instancias a la vez no dejan un JSON a medias
            cache.parent.mkdir(parents=True, exist_ok=True); tmp = cache.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"version": VERSION, "firma": f, "datos": r}, ensure_ascii=False, default=str), encoding="utf-8")
            os.replace(tmp, cache)
        except OSError: pass
    return json.loads(json.dumps(r, ensure_ascii=False, default=str)) if r is not None else None  # misma forma que desde la caché


def bombear(q):
    while True: evento(q.get())


def aplicar_coach(r, c=None):
    """F12: con una regla de tu coach, ESA es tu regla de hoy (franja y En vivo) y se arma el informe para mandarle.
    Se aplica después de la caché (cambiar de coach no exige recalcular nada). Devuelve r."""
    c = gui.coach() if c is None else c
    V = (r or {}).get("vistas")
    if not c or not isinstance(V, dict): return r
    ps = [p for p in ((r.get("resumen") or {}).get("partidas") or [])[:20] if p.get("muertes14_25") is not None]
    ok = sum(p["muertes14_25"] <= c["tope"] for p in ps)
    V["regla_hoy"] = {"metrica": "muertes", "tope": c["tope"], "coach": True, "texto": f"Regla de tu coach: {c['texto']}",
                      "numero": f"La cumpliste en {ok} de tus últimas {len(ps)} partidas (≤ {c['tope']} muertes del 14 al 25)." if ps else "Aún no hay partidas con este dato.",
                      "ok": ok, "n": len(ps)}
    V["informe_coach"] = "\n".join([f"Racha · informe para tu coach ({time.strftime('%Y-%m-%d')})", f"Regla: {c['texto']} (≤ {c['tope']} muertes del 14 al 25)",
                                     f"Cumplida en {ok} de {len(ps)} partidas", ""] +
                                    [f"{p.get('fecha', '?')} · {p.get('campeon', '?')} vs {p.get('rival') or '?'} · {'victoria' if p.get('win') else 'derrota'} · "
                                     f"muertes 14–25: {p['muertes14_25']} {'cumplida' if p['muertes14_25'] <= c['tope'] else 'fallada'}" for p in ps])
    return r


AJENA = "Esta PC guarda el historial de otra cuenta: para el tuyo, usa Racha en tu PC."


INDICE = [[]]  # todas tus partidas (score.resumen «indice»): fuera de ESTADO para no mandar ~100 KB en cada /api/estado


def refrescar():  # lee ~300 JSON (o la caché): en su hilo, para no frenar la cola
    r = None if gui.ajeno(gui.CUENTA[0]) else aplicar_coach(rendimiento_rapido())  # historial de otra cuenta: no mostrarlo como tuyo
    INDICE[0] = ((r or {}).get("resumen") or {}).get("indice") or []
    if r and "indice" in (r.get("resumen") or {}): r = {**r, "resumen": {k: v for k, v in r["resumen"].items() if k != "indice"}}
    with LOCK:
        if gui.ajeno(gui.CUENTA[0]): r = None; ESTADO["descarga"] = AJENA  # la cuenta pudo llegar mientras se calculaba
        ESTADO.update(rendimiento=r, v=ESTADO["v"] + 1, **({} if r is not None else {"previa": None}))
    vistas_previas(r)  # siempre: «ultima» es la última partida grabada en esta PC, también con cuenta ajena
    if r is not None and gui.es_base(): tus_builds()  # «Tu build» (datos/meta) es del dueño  # tu build propia relee las timelines: al final
    builds_del_backend(); sync_nube()


def nube_publica():
    """Lo que la página puede ver de tu sesión (sin el token)."""
    import nube
    s = nube.sesion()
    return {k: s.get(k) for k in ("email", "nombre", "sync", "cuentas")} if s else None


def sync_nube():
    """Sube a tu cuenta en la nube tu Riot ID, tus ajustes y el resumen de tus partidas (si iniciaste sesión)."""
    import nube
    if not nube.sesion(): return
    with LOCK: e = dict(ESTADO)
    ajena = gui.es_base() and gui.ajeno(gui.CUENTA[0])  # la carpeta base es de otra persona: sus partidas no son tuyas
    nube.sincronizar(None if ajena else e.get("rendimiento"), e.get("cuenta"), e.get("plataforma"), e.get("ajustes"),
                     principal=gui.es_base() and not ajena)  # otra cuenta tuya: se vincula y sube marcada, sin pisar la principal del grupo
    with LOCK: ESTADO.update(nube=nube_publica(), v=ESTADO["v"] + 1)


def vistas_previas(r):
    """Fuera del champ select y de la partida, Selección y En vivo no quedan vacías: Selección = tu mejor pick contra tu
    rival más frecuente (lo mismo que verías en champ select); En vivo = la última foto de tu última partida grabada."""
    previa = ultima = None
    try:
        V = (r or {}).get("vistas") or {}
        pos = V.get("pos"); fr = ((V.get("draft") or {}).get(pos) or {}).get("frecuentes") or []
        if pos and fr:
            previa = dict(draft_json(pos, gui.recomendaciones(pos, [fr[0]["rival"]])), previa=True)
    except Exception: previa = None  # sin partidas suficientes draft.py truena: Selección muestra Draft como antes
    try:
        fs = sorted(companion.VIVO.glob("*.jsonl"))
        if fs:
            lineas = fs[-1].read_text(encoding="utf-8").strip().splitlines()
            d = json.loads(lineas[-1]); d = d.get("foto", d)
            if (m := companion.meta_fase(d)): ultima = {**m, "texto": gui.texto_meta(m), "recibido": None, "archivo": fs[-1].stem}
    except (OSError, ValueError, KeyError, IndexError, AttributeError): ultima = None
    with LOCK:
        if gui.ajeno(gui.CUENTA[0]): previa = None  # un hilo viejo pudo seguir aquí después de que la cuenta ajena limpió
        ESTADO.update(previa=previa, ultima=ultima, v=ESTADO["v"] + 1)


RELEASES = "https://api.github.com/repos/C0z1/racha.gg/releases/latest"


def version_mayor(a, b):
    """True si la versión a («v0.6.1») es mayor que b («0.6.0»); lo que no se entienda, False."""
    try: return tuple(map(int, a.lstrip("v").split("."))) > tuple(map(int, b.lstrip("v").split(".")))
    except (ValueError, AttributeError): return False


DESCARGAS = "https://github.com/C0z1/racha.gg/releases/download/"
QUIETO = {None, "None", "inicio", "Lobby", "EndOfGame"}  # fases en que se puede cerrar Racha para actualizar
MAX_INSTALADOR = 300 * 2**20  # bytes: el instalador pesa ~30 MB; más que esto no es nuestro


def instalador_de(d):
    """(url, sha256) del instalador del release `d` de GitHub, o None si falta o no viene con su sha256."""
    for a in d.get("assets") or []:
        url, dig = str(a.get("browser_download_url", "")), str(a.get("digest") or "")
        if re.fullmatch(r"Racha-Setup-[\d.]+\.exe", str(a.get("name", ""))) and url.startswith(DESCARGAS) and re.fullmatch(r"sha256:[0-9a-f]{64}", dig):
            return url, dig[7:]
    return None


def bajar_verificado(url, sha, destino):
    """Baja `url` a `destino` y comprueba su sha256; si no cuadra, lo borra y devuelve False (nunca se instala)."""
    import hashlib
    h, n = hashlib.sha256(), 0
    tmp = destino.with_suffix(".part")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "racha"}), timeout=60) as r, open(tmp, "wb") as f:
            while b := r.read(1 << 16):
                n += len(b)
                if n > MAX_INSTALADOR: raise OSError("demasiado grande")
                h.update(b); f.write(b)
        if h.hexdigest() != sha: raise OSError("sha256 distinto")
        os.replace(tmp, destino); return True
    except OSError:
        try: tmp.unlink()
        except OSError: pass
        return False


def actualizar(version, url, sha, espera=30):
    """Auto-actualización (solo en la versión instalada): baja el instalador, verifica su sha256, espera a que no estés
    en selección ni en partida y lo corre en silencio; el instalador cierra Racha y la vuelve a abrir."""
    import tempfile
    destino = pathlib.Path(tempfile.gettempdir()) / f"Racha-Setup-{version.lstrip('v')}.exe"
    if not bajar_verificado(url, sha, destino):
        with LOCK: ESTADO["nueva"] = {**(ESTADO["nueva"] or {}), "estado": "No se pudo verificar la descarga: actualiza a mano."}; ESTADO["v"] += 1
        return
    with LOCK: ESTADO["nueva"] = {**(ESTADO["nueva"] or {}), "estado": "Lista: se instala sola cuando no estés en partida."}; ESTADO["v"] += 1
    while True:
        with LOCK: fase = ESTADO.get("fase")
        if fase in QUIETO: break
        time.sleep(espera)
    subprocess.Popen([str(destino), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/RACHA=" + ("--fondo" if FONDO[0] and not ventana.viva() else "")],  # con ventana abierta, vuelve con ventana
                     env={**os.environ, "DATOS_DIR": str(gui.BASE)})  # no la cuenta activa: Racha reabría con esa como base y anidaba cuentas/ (2026-11-18)


ACTUALIZANDO = threading.Lock()  # una sola búsqueda/descarga/instalación a la vez (al arrancar, cada 30 min o con el botón)
BUSCAR_CADA = 1800  # s: una versión publicada aparece sin reiniciar Racha


def parche_tuyo():
    """{parche, url, n, tuyos} del último parche: lo que cambió de tus campeones (5+ partidas en un rol), tus 8 rivales más
    frecuentes y los ítems de tus builds (parche.py). None sin red la primera vez o sin partidas leíbles."""
    import collections, builds, parche
    d = parche.ultimo()
    if not d: return None
    pool, rivales, cores = set(), [], set()
    if not gui.ajeno(gui.CUENTA[0]):
        try:
            with gui.DRAFT:
                import draft
                pares = [(c, pos) for pos in POSICIONES for c in draft.pool(pos)]
                rivales = [o for o, _ in collections.Counter(g["opp"] for g in draft.games if g["opp"] != "?").most_common(8)]
            pool = {c for c, _ in pares}
            for c, pos in pares: cores |= {x[2] for x in (builds.guardado_dict(c, pos) or {}).get("core") or [] if len(x) > 2}
        except Exception: pass  # sin partidas: el parche igual, sin «lo tuyo»
    try: campeones, rivales, items = parche.intereses(pool, rivales, cores)
    except Exception: campeones, items = list(pool), []  # sin Data Dragon: los nombres de la API (casi siempre iguales)
    return {"parche": d["parche"], "url": d["url"], "n": len(d["cambios"]), "tuyos": parche.relevantes(d["cambios"], campeones, rivales, items)}


def vigilar_parche(cada=6 * 3600):
    """El resumen del parche al arrancar y cada 6 h (la página de Riot se mira a lo más cada 6 h; cada nota, una vez)."""
    while True:
        try: p = parche_tuyo()
        except Exception: p = None
        if p:
            with LOCK: ESTADO.update(parche=p, v=ESTADO["v"] + 1)
        time.sleep(cada)


def vigilar_version(cada=BUSCAR_CADA):
    """Busca versión nueva al arrancar y cada `cada` s (nadie tiene que instalar a mano)."""
    while True:
        buscar_version(); time.sleep(cada)


def buscar_version():
    """¿Hay una versión de Racha más nueva en GitHub Releases? Avisa y, en la versión instalada, la baja y la instala sola
    cuando no estés en selección ni en partida. Si ya hay una en curso, no hace nada."""
    if not ACTUALIZANDO.acquire(blocking=False): return
    try:
        _buscar_version()
        with LOCK:
            if not (ESTADO.get("nueva") or {}).get("version"): ESTADO.update(nueva=None, al_dia=time.time(), v=ESTADO["v"] + 1)  # no hay nueva: «Al día»
    finally: ACTUALIZANDO.release()


def _buscar_version():
    try:
        req = urllib.request.Request(RELEASES, headers={"User-Agent": "racha", "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=10) as r: d = json.load(r)
    except (OSError, ValueError): return
    if not (version_mayor(d.get("tag_name", ""), VERSION) and str(d.get("html_url", "")).startswith("https://github.com/")): return
    inst = instalador_de(d) if getattr(sys, "frozen", False) else None  # desde el código fuente solo se avisa
    with LOCK: ESTADO.update(nueva={"version": d["tag_name"], "url": d["html_url"], "estado": "Bajando la actualización…" if inst else None}, v=ESTADO["v"] + 1)
    if inst: actualizar(d["tag_name"], *inst)


MOVER_S = 90  # el modo mover se apaga solo: una franja que capta clics no puede quedarse así por olvido


def apagar_mover(desde):
    with LOCK:
        if ESTADO.get("mover_franja") == desde: ESTADO.update(mover_franja=False, v=ESTADO["v"] + 1)


def guardar_franja(clave, v):
    """La franja guarda su posición al soltarla (modo mover): como un ajuste más, también en la nube."""
    try: a = gui.guardar_ajuste(clave, v)
    except (ValueError, OSError): return
    with LOCK: ESTADO.update(ajustes=a, v=ESTADO["v"] + 1)


def al_dia():
    """Al conectar el cliente: baja de él las partidas que falten en la carpeta de la cuenta activa (sin key; las que ya
    están se saltan). Si entró alguna, recalcula todo."""
    try:
        import cliente_v5
        with DESCARGANDO:
            nuevas, _ = cliente_v5.descargar()
            reparadas = cliente_v5.unificar()  # carpetas mezcladas por 0.26–0.27 (y las de los amigos)
        if nuevas or reparadas: refrescar()
    except Exception: pass


def primera_vez():
    """Al abrir Racha (o el cliente): encola tu historial completo si aún no está (con invitación o key, por Riot; sin
    ellas, las últimas 20 de tu cliente). Lo bajado ya se ve al instante: refrescar() lee el disco primero."""
    import os
    raw = pathlib.Path(os.environ.get("DATOS_DIR") or gui.REPO / "datos" / "raw")
    if (raw / "historial.json").exists(): return  # historial completo: lo nuevo llega por al_dia y tras cada partida
    if not gui.dueno_de(raw) and not (companion.lcu("/lol-summoner/v1/current-summoner") or {}).get("gameName"): return  # sin cuenta conocida ni cliente
    encolar(1, raw, gui.dueno_de(raw))


DESCARGANDO = threading.Lock()
COLA, EN_COLA = queue.PriorityQueue(), set()  # descargas: una sola cola y un solo trabajador (bajador), que es el único que escribe «descarga»
REFRESCO_CADA = 25  # partidas entre refrescos de la vista mientras baja (cada refresco relee la carpeta)


def encolar(prio, raw=None, riot_id=None, n="todo"):
    """Pide una descarga (0 = la partida recién jugada, 1 = tu cuenta activa, 2 = la dueña de la PC). Repetidas se ignoran.
    Sin trabajador (pruebas, demo) solo queda en la cola: nunca baja nada."""
    raw = pathlib.Path(raw or gui.RAW); k = (str(raw), str(n))
    if k in EN_COLA: return
    EN_COLA.add(k); COLA.put((prio, time.time(), str(raw), riot_id, str(n)))


def bajador():
    """El único que descarga: de la cola, de a una, por prioridad."""
    while True:
        _, _, raw, rid, n = COLA.get()
        EN_COLA.discard((raw, n))
        try: descargar_todo(n, pathlib.Path(raw), rid)
        except Exception as e: registrar_salud(f"descarga: {e!r}")


def registrar_salud(txt):
    try:
        f = gui.REPO / "datos" / "salud" / "descargas.log"; f.parent.mkdir(parents=True, exist_ok=True)
        with f.open("a", encoding="utf-8") as h: h.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {txt}\n")
    except OSError: pass


def rango_api(puuid, region):
    """Tu solo/dúo de la Riot API (league-v4 por el backend) en el formato de companion.rango; None sin dato."""
    import re
    if not puuid or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", str(puuid)): return None
    try: es = companion.backend("GET", f"/v1/riot/{region}/lol/league/v4/entries/by-puuid/{puuid}", base=gui.REPO) or []
    except Exception: return None
    return companion.rango({"queues": [{"queueType": e.get("queueType"), "tier": e.get("tier"), "division": e.get("rank"),
                                        "leaguePoints": e.get("leaguePoints"), "wins": e.get("wins"), "losses": e.get("losses")}
                                       for e in es if isinstance(e, dict)]})


def principal(puuid, region, nombres):
    """El campeón con más maestría de ese jugador (champion-mastery top por el backend), o None."""
    import re
    if not puuid or not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", str(puuid)): return None
    try: ms = companion.backend("GET", f"/v1/riot/{region}/lol/champion-mastery/v4/champion-masteries/by-puuid/{puuid}/top?count=1", base=gui.REPO) or []
    except Exception: return None
    return nombres.get(ms[0].get("championId")) if isinstance(ms, list) and ms and isinstance(ms[0], dict) else None


def armar_lobby(intentos=4, espera=20):
    """Los 10 jugadores con su rango (vista En partida). Tu puuid sale del cliente; spectator-v5 (1 llamada) y league-v4
    (10, en serie) por el backend. Riot publica la partida unos segundos después de cargar: se reintenta."""
    import urllib.error
    yo = (companion.lcu("/lol-summoner/v1/current-summoner") or {}).get("puuid")
    plat = ESTADO.get("plataforma") or (gui.cuenta_guardada() or {}).get("region")
    if not yo or plat not in gui.RUTAS: return
    for i in range(intentos):
        if ESTADO["fase"] not in ("InProgress", "Reconnect"): return
        try: g = companion.backend("GET", f"/v1/riot/{plat}/lol/spectator/v5/active-games/by-summoner/{yo}", base=gui.REPO)
        except (urllib.error.URLError, OSError, ValueError): g = None  # 404 aún no publicada, 429, sin red
        try: import builds; runas = builds.ddragon()[1]
        except Exception: runas = {}
        if (js := companion.lobby(g, yo, {**gui.NOMBRES, **companion.nombres_lcu()}, runas)):
            nombres = {**gui.NOMBRES, **companion.nombres_lcu()}
            for j in js:
                pu = j.pop("puuid"); j["rango"] = rango_api(pu, plat); j["principal"] = principal(pu, plat, nombres); evento(("lobby", js))  # fila a fila: se ve llenarse
            return
        if i < intentos - 1: time.sleep(espera)


def buscar_cuenta(riot_id, region):
    """Comprueba que el Riot ID existe (Riot API por el backend, o con tu key) y lo guarda; luego baja sus partidas.
    Es el «inicio de sesión» posible hoy: el oficial de Riot (RSO) solo se da a apps con production key aprobada."""
    import urllib.error, urllib.parse
    try: c = gui.validar_cuenta(riot_id, region)  # se guarda solo si existe: un TAG mal escrito no borra tu cuenta buena
    except ValueError: return False, "Escribe tu Riot ID como Nombre#TAG y elige tu región."
    nombre, _, tag = c["riot_id"].rpartition("#")
    ruta = "asia" if gui.RUTAS[c["region"]] == "sea" else gui.RUTAS[c["region"]]
    q = urllib.parse.quote
    try:
        r = companion.backend("GET", f"/v1/riot/{ruta}/riot/account/v1/accounts/by-riot-id/{q(nombre, safe='')}/{q(tag, safe='')}", base=gui.REPO)
    except urllib.error.HTTPError as e:
        if e.code == 404: return False, f"No existe la cuenta {c['riot_id']} en esa región."
        r = None
    except OSError: r = None
    gui.guardar_cuenta(c["riot_id"], c["region"])
    rango = rango_api(r.get("puuid"), c["region"]) if isinstance(r, dict) else None  # tu rango ya, sin esperar la descarga
    with LOCK:
        cuenta = ESTADO.get("cuenta") or c["riot_id"]
        ESTADO.update(cuenta=cuenta, **({"rango": rango, "perfil": gui.perfil(rango, cuenta)} if rango else {}), v=ESTADO["v"] + 1)
    encolar(0, gui.RAW, c["riot_id"])  # la cuenta que buscaste, con prioridad
    hallada = r and r.get("gameName")
    return True, (f"Encontrada: {r['gameName']}#{r.get('tagLine', tag)}. Bajando tus partidas…" if hallada
                  else f"Guardada: {c['riot_id']}. Bajando tus partidas…")


def descargar_todo(n="todo", raw=None, riot_id=None):
    """Un trabajo de la cola: baja el historial de clasificatorias (descargar.py; incremental y reanudable) de esa carpeta y
    esa cuenta. Si es la carpeta que estás viendo, el avance va a «descarga» y la vista se refresca cada 25 partidas."""
    raw = pathlib.Path(raw or gui.RAW)
    if not DESCARGANDO.acquire(blocking=False): return encolar(1, raw, riot_id, n)  # otra en curso (al_dia): vuelve a la cola
    try:
        visible = raw == pathlib.Path(gui.RAW)
        def aviso(t):
            if visible:
                with LOCK: ESTADO.update(descarga=t, v=ESTADO["v"] + 1)
        if not gui.puede_descargar():  # sin invitación ni key: las últimas 20 del cliente
            import cliente_v5
            aviso("Bajando tus últimas 20 partidas desde tu cliente de LoL…")
            nuevas, msg = cliente_v5.descargar(raw)
            aviso(msg + (" Con una invitación o tu propia key se baja todo tu historial." if nuevas or "ya estaban" in msg else ""))
            if nuevas: refrescar()
            return
        if raw == pathlib.Path(gui.BASE) and gui.ajeno(gui.CUENTA[0]) and not riot_id:  # carpeta de otra persona: no se pisa su perfil
            return aviso(AJENA)
        rid = riot_id or gui.dueno_de(raw) or (gui.CUENTA[0] if visible else None)
        aviso("Revisando tu historial…")
        ult = [0]
        def eco(l):
            if m := re.fullmatch(r"progreso (\d+)/(\d+)", l):
                a, b = int(m.group(1)), int(m.group(2)); aviso(f"Bajando tu historial: {a} de {b}")
                if visible and a - ult[0] >= REFRESCO_CADA: ult[0] = a; threading.Thread(target=refrescar, daemon=True).start()  # aparecen mientras bajan
            elif m := re.fullmatch(r"detalles (\d+)/(\d+)", l): aviso(f"Tu historial ya está; completando los detalles de las partidas viejas: {m.group(1)} de {m.group(2)}")
            elif m := re.fullmatch(r"pausa (\d+)", l): aviso(f"En pausa por el límite de Riot: sigue en {m.group(1)} s")
        code, out = gui.descargar(n, raw, rid, eco)
        if code in (0, 3):
            total = sum(1 for _ in raw.glob("*_*.json"))
            aviso(f"Listo: {total} partidas guardadas, al día."); refrescar()
        else:
            aviso((out.strip().splitlines() or [f"falló ({code})"])[-1]); registrar_salud(f"descargar.py {code}: {out.strip()[-300:]}")
    finally: DESCARGANDO.release()


def tus_builds():
    """«Tu build» sin key (builds.guardar_tuyas) si hay partidas más nuevas que builds.json; un fallo no tumba nada."""
    import builds, os
    raw = pathlib.Path(os.environ.get("DATOS_DIR") or gui.REPO / "datos" / "raw"); f = builds.META / "builds.json"
    try:
        nuevo = max((p.stat().st_mtime for p in raw.glob("*_*.json")), default=0)
        if nuevo and (not f.exists() or f.stat().st_mtime < nuevo): builds.guardar_tuyas()
    except Exception: pass


BAJADA = [0.0]  # cuándo se bajaron por última vez las builds del backend
USADO, PING = set(), [None]  # qué partes de Racha se usaron hoy · día del último ping


def builds_del_backend(cada=3600):
    """A lo más una vez por hora: las builds de los onetricks del top que subió el admin (sin key) y si eres admin
    (para mostrar «Invitar amigos» en Ajustes). Un fallo no tumba nada."""
    import builds
    if time.time() - BAJADA[0] < cada: return
    BAJADA[0] = time.time()
    try: builds.bajar()
    except Exception: pass
    try: import matchups; matchups.bajar()  # el matchup Master+ también para quien no tiene key
    except Exception: pass
    try: admin = companion.backend("GET", "/v1/admin/invitados", base=gui.REPO)
    except Exception: admin = None  # 403 = no eres admin; sin red, igual
    try: grupo = companion.backend("GET", "/v1/grupo", base=gui.REPO)
    except Exception: grupo = None
    with LOCK: ESTADO.update(admin=admin, grupo=grupo if isinstance(grupo, list) else None, v=ESTADO["v"] + 1)


def ping():
    """Métricas anónimas (solo si las prendiste en Ajustes): una vez al día, al terminar una partida, qué partes usaste.
    Sin Riot ID, sin correo y sin código: el backend solo suma contadores por día, versión y región."""
    hoy = time.strftime("%Y-%m-%d")
    if not gui.ajustes().get("metricas") or PING[0] == hoy: return
    with LOCK: region = ESTADO.get("plataforma")
    with LOCK: avisos = sum(1 for a in ESTADO.get("avisos") or [] if a.get("franja"))  # F5: cuántos salieron en la franja en la última partida
    with LOCK: resp = dict(SIRVIO)  # respuestas a «¿te sirvieron los avisos?» desde el último ping
    try: companion.backend("POST", "/v1/ping", {"version": VERSION, "region": region or "?", "avisos": avisos, **{f"sirvio_{k}": v for k, v in resp.items()},
                                                **{k: k in USADO for k in ("overlay", "champ_select", "revision", "sombra")}}, gui.REPO)
    except Exception: return
    PING[0] = hoy; USADO.clear()
    with LOCK:
        for k, v in resp.items(): SIRVIO[k] -= v  # lo que se contestó mientras salía el ping queda para el siguiente


def reportar(texto, vista):
    """Manda tu reporte privado (lo lee solo quien administra Racha) con la versión, la pantalla, la fase y el último aviso."""
    with LOCK: fase, aviso = ESTADO.get("fase"), ESTADO.get("descarga")
    cuerpo = {"texto": (texto.strip() + (f"\n\nÚltimo aviso en pantalla: {aviso}" if aviso else ""))[:4000], "version": VERSION, "vista": vista, "fase": fase}
    import urllib.error
    try: ok = companion.backend("POST", "/v1/reporte", cuerpo, gui.REPO) is not None
    except urllib.error.HTTPError as e: ok = "limite" if e.code == 429 else False
    except Exception: ok = False
    msg = ("Gracias: tu reporte llegó." if ok is True else "Ya mandaste varios reportes hoy: mañana puedes mandar más, o abre un issue en GitHub."
           if ok == "limite" else "No se pudo mandar (¿sin internet o sin código/sesión?). Puedes abrir un issue en GitHub.")
    with LOCK: ESTADO.update(reporte=msg, v=ESTADO["v"] + 1)


def invitar(nombre, email):
    """Admin: crea el código de un amigo (y permite su correo de Google). El código solo se muestra esta vez."""
    import urllib.error
    try: r = companion.backend("POST", "/v1/admin/invitados", {"nombre": nombre, "email": email or None}, gui.REPO); err = None
    except urllib.error.HTTPError as e:
        r, err = None, {400: "Nombre o correo inválidos.", 403: "Solo quien administra Racha puede invitar.", 409: "Ya invitaste a alguien con ese nombre."}.get(e.code, f"El servidor respondió {e.code}.")
    except Exception: r, err = None, "Sin conexión con el servidor."
    BAJADA[0] = 0  # la lista de invitados se vuelve a pedir
    with LOCK: ESTADO.update(invitacion=r or {"error": err}, v=ESTADO["v"] + 1)
    builds_del_backend()


def vigilar_cuenta(q, cada=10):
    """Cada `cada` s lee la cuenta con sesión en el cliente (solo lectura); al cambiar, manda su rango y su «gameName#tag»."""
    ultima, vuelta, m = None, 0, None
    while True:
        s = companion.lcu("/lol-summoner/v1/current-summoner") or {}
        nueva = s.get("gameName") and (c := f"{s['gameName']}#{s.get('tagLine', '')}") != ultima
        if nueva:
            ultima = c; q.put(("rango", companion.rango(companion.lcu("/lol-ranked/v1/current-ranked-stats"))))
            q.put(("cuenta", c, s.get("profileIconId"), s.get("puuid")))
            if ESTADO.get("conectado"): threading.Thread(target=primera_vez, daemon=True).start()  # LoL recién abierto
            threading.Thread(target=al_dia, daemon=True).start()  # las que se jugaron con Racha cerrada o sin guardar
        if s.get("gameName") and (nueva or vuelta % 6 == 0):  # tus últimas partidas del cliente (sin key): al conectar y cada minuto
            h = companion.lcu("/lol-match-history/v1/products/lol/current-summoner/matches?begIndex=0&endIndex=19")
            if h:
                q.put(("region", REGION.get(str(h.get("platformId") or "").upper(), h.get("platformId")), str(h.get("platformId") or "").lower()))
                if not gui.NOMBRES: gui.NOMBRES.update(companion.nombres_lcu())
                m = m or {**gui.NOMBRES, **companion.nombres()}; q.put(("cliente", companion.historial(h, m)))
        vuelta += 1; time.sleep(cada)


def precargar():  # import draft lee tus ~300 partidas (~4 s): al arrancar, para que el primer champ select no lo espere
    try: import draft  # noqa: F401
    except Exception: pass  # sin partidas suficientes truena; el trabajador lo reporta al llegar a champ select


def estado():
    with LOCK: return json.dumps(ESTADO, ensure_ascii=False, default=str)


POSICIONES = {"TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"}


def ficha_cualquiera(champ, pos, rival=None):
    """{champ, pos, rival, tu, matchup, build} de cualquier campeón, aunque no sea de tu pool. tu = None sin partidas tuyas
    leíbles (otra cuenta ajena en esta PC); matchup = None sin datos Master+ del par; build = build_para."""
    tu = mu = None
    if not gui.ajeno(gui.CUENTA[0]):
        try:
            with gui.DRAFT: import draft; tu = draft.historial(champ, pos, rival)
        except Exception: tu = None  # sin partidas en esta carpeta: draft no carga
    if rival:
        try: import matchups; mu = matchups.para_ficha(champ, pos, rival)
        except Exception: mu = None
    return {"champ": champ, "pos": pos, "rival": rival, "tu": tu, "matchup": mu, "build": build_para(champ, pos)}


RANGOS = {"iron", "bronze", "silver", "gold", "platinum", "emerald", "diamond", "master", "grandmaster", "challenger"}
REGION = {"LA1": "LAN", "LA2": "LAS", "NA1": "NA", "BR1": "BR", "EUW1": "EUW", "EUN1": "EUNE", "KR": "KR", "JP1": "JP",
          "OC1": "OCE", "TR1": "TR", "RU": "RU", "ME1": "ME", "SG2": "SEA", "TW2": "TW", "VN2": "VN"}


def imagen(tipo, nombre):
    """PNG de Data Dragon (campeón por nombre o ítem por id), en caché en disco; None si no existe."""
    import builds
    if tipo == "champion":
        d, n = builds.ddragon()[2], builds.norm(nombre)
        # «Nunu & Willump» llega como «NunuWillump»: si no hay exacto, el campeón más largo que sea prefijo («nunu»)
        c = d.get(n) or d.get(max((k for k in d if n.startswith(k)), key=len, default=""))
        if not c: return None
        nombre = c[0]  # «Wukong» → «MonkeyKing»
    if tipo == "perk":  # runa o árbol por id: su ícono está en runesReforged (sin versión en la ruta del CDN)
        try: icon = (builds.runas_info().get(int(nombre)) or {}).get("icon")
        except Exception: icon = None
        if not icon or not re.fullmatch(r"[\w/.-]{5,120}\.png", icon) or ".." in icon: return None
    if tipo == "rango" and nombre not in RANGOS: return None
    if tipo == "minion" and nombre != "caster": return None
    f = IMG / tipo / f"{nombre}.png"
    if not f.exists():
        if tipo == "minion":  # acuerdo 21: el caster de CommunityDragon en la tarjeta de CS
            url = "https://raw.communitydragon.org/latest/game/assets/characters/sru_orderminionranged/hud/bluerange_circle.png"
        elif tipo == "perk": url = f"https://ddragon.leagueoflegends.com/cdn/img/{icon}"
        elif tipo == "rango":  # emblema de la liga (CommunityDragon: los mismos archivos que usa el cliente)
            url = f"https://raw.communitydragon.org/latest/plugins/rcp-fe-lol-static-assets/global/default/images/ranked-emblem/emblem-{nombre}.png"
        else:
            v = builds.get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=builds.DIA)[0]
            url = f"https://ddragon.leagueoflegends.com/cdn/{v}/img/{tipo}/{nombre}.png"  # champion, item, profileicon
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "racha"}), timeout=15) as r: b = r.read()
        except OSError: return None
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b)
    return f.read_bytes()


def tier_list():
    """{POS: blob de builds.tier} de builds.json, más «actual»: el parche de Data Dragon («16.23»), o None sin red ni caché."""
    import builds
    try: d = json.loads((builds.META / "builds.json").read_text(encoding="utf-8"))
    except (OSError, ValueError): d = {}
    out = {k.split("|")[1]: v for k, v in d.items() if k.startswith("Tier|") and isinstance(v, dict)}
    try: out["actual"] = ".".join(builds.get("https://ddragon.leagueoflegends.com/api/versions.json", ttl=builds.DIA)[0].split(".")[:2])
    except Exception: out["actual"] = None
    return out


RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autoarranque(on=None):
    """¿HTC arranca con Windows (HKCU Run «HTC» = exe --fondo)? Con on, lo pone o lo quita. None fuera del .exe."""
    if not getattr(sys, "frozen", False) or gui.winreg is None: return None
    w = gui.winreg
    try:
        with w.OpenKey(w.HKEY_CURRENT_USER, RUN, 0, w.KEY_READ | w.KEY_SET_VALUE) as k:
            if on is True: w.SetValueEx(k, "HTC", 0, w.REG_SZ, f'"{sys.executable}" --fondo')
            elif on is False:
                try: w.DeleteValue(k, "HTC")
                except FileNotFoundError: pass
            try: return bool(w.QueryValueEx(k, "HTC")[0])
            except FileNotFoundError: return False
    except OSError: return None


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def enviar(self, code, cuerpo, tipo):
        self.send_response(code); self.send_header("Content-Type", tipo); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; img-src 'self' data:; font-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'")
        self.end_headers(); self.wfile.write(cuerpo)

    def do_GET(self):
        # contra DNS rebinding: otra web no puede leer el estado aunque resuelva su dominio a 127.0.0.1
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"): return self.enviar(403, b"", "text/plain")
        # una página de otro sitio ni siquiera recibe 200; sin el header (http.client: otro_htc, humo, salud) pasa como antes.
        # /oauth es la vuelta de Google (navegación cross-site); su state de un solo uso la protege
        if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none") and not self.path.startswith("/oauth?"):
            return self.enviar(403, b"", "text/plain")
        VIVO[0] = time.time()
        if self.path == "/": return self.enviar(200, (WEB / "index.html").read_bytes(), "text/html; charset=utf-8")
        if m := re.fullmatch(r"/fonts/(mulish|inter)\.woff2", self.path):  # empaquetadas (OFL): la CSP no deja cargar Google Fonts
            return self.enviar(200, (WEB / "fonts" / f"{m.group(1)}.woff2").read_bytes(), "font/woff2")
        if self.path in ("/icono.png", "/favicon.ico"): return self.enviar(200, (WEB / "icono.png").read_bytes(), "image/png")  # ícono de la ventana de Edge --app
        if self.path.startswith("/oauth?"):  # Google vuelve aquí tras «Continuar con Google» (el navegador del usuario)
            import nube
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                nube.completar((q.get("code") or [""])[0], (q.get("state") or [""])[0], self.server.server_address[1])
                with LOCK: ESTADO.update(nube=nube_publica(), ajustes=gui.ajustes(), v=ESTADO["v"] + 1)  # ajustes: los restaurados de la nube
                threading.Thread(target=sync_nube, daemon=True).start()
                msg = "Listo: tu cuenta de Racha quedó guardada en la nube. Ya puedes cerrar esta pestaña y volver a Racha."
            except (ValueError, OSError) as e: msg = str(e) if isinstance(e, ValueError) else "No pude hablar con el servidor de Racha."
            pagina = f'<!doctype html><meta charset="utf-8"><title>Racha</title><body style="margin:0;display:grid;place-items:center;height:100vh;background:#24111A;color:#F2F4F7;font:600 18px Segoe UI,sans-serif"><p style="max-width:460px;text-align:center">{html.escape(msg)}</p>'
            return self.enviar(200, pagina.encode(), "text/html; charset=utf-8")
        if self.path == "/api/campeones":  # el buscador de «Otro campeón» en Selección
            try: import builds; cs = builds.campeones()
            except Exception: cs = []  # sin Data Dragon: el buscador queda vacío, nada se rompe
            return self.enviar(200, json.dumps(cs, ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if self.path.startswith("/api/ficha?"):  # cualquier campeón contra tu rival: tu historial, el matchup Master+ y su build
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            champ, pos, rival = q.get("champ", ""), q.get("pos", ""), q.get("rival") or None
            if not re.fullmatch(r"[A-Za-z]{2,30}", champ) or pos not in POSICIONES or (rival and not re.fullmatch(r"[\w' .&-]{2,30}", rival)):
                return self.enviar(400, b"{}", "application/json")
            return self.enviar(200, json.dumps(ficha_cualquiera(champ, pos, rival), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if self.path == "/api/tier":  # Tier list por parche: los «Tier|POS» que dejó builds.py --ladder (o bajó del backend)
            return self.enviar(200, json.dumps(tier_list(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        if self.path == "/api/partidas":  # Partidas: el índice completo, una vez; la página filtra por cola y carga de 50 en 50
            return self.enviar(200, json.dumps(INDICE[0]).encode(), "application/json; charset=utf-8")
        if m := re.fullmatch(r"/api/partida\?id=([A-Z0-9]{2,5}_\d{1,15})", self.path):  # «Ver»: la revisión de esa partida
            if gui.ajeno(gui.CUENTA[0]) or not (gui.RAW / f"{m.group(1)}.json").is_file(): return self.enviar(404, b"{}", "application/json")
            return self.enviar(200, json.dumps(gui.ultima_partida(m.group(1))).encode(), "application/json; charset=utf-8")
        if self.path == "/api/estado" or self.path.startswith("/api/estado?"):
            if self.path == f"/api/estado?desde={ESTADO['v']}":  # nada cambió desde la última vez: sin cuerpo
                self.send_response(304); self.send_header("Cache-Control", "no-store"); self.end_headers(); return
            return self.enviar(200, estado().encode(), "application/json; charset=utf-8")
        if m := re.fullmatch(r"/img/(champion|item|profileicon|rango|minion)/(\w{1,40})\.png", self.path) or re.fullmatch(r"/img/(perk)/(\d{1,5})\.png", self.path):
            if b := imagen(*m.groups()): return self.enviar(200, b, "image/png")
        self.enviar(404, b"", "text/plain")

    def do_POST(self):
        # X-HTC obliga a un preflight CORS que no contestamos: otra web no puede mandar este POST, aunque el Host cuadre
        if self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost") or self.headers.get("X-HTC") != "1":
            try: self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096))  # leer antes de rechazar: si no,
            except (ValueError, OSError): pass                                              # Windows corta la conexión
            return self.enviar(403, b"", "text/plain")
        if self.path in ("/api/google", "/api/google/salir", "/api/google/borrar", "/api/google/sync"):
            import nube
            if self.path == "/api/google":
                try: url = nube.iniciar(self.server.server_address[1])
                except (OSError, ValueError): url = None
                if not url: return self.enviar(503, b'{"error":"sin servidor o sin cliente de Google"}', "application/json")
                webbrowser.open(url); return self.enviar(200, b"{}", "application/json")
            if self.path == "/api/google/sync": threading.Thread(target=sync_nube, daemon=True).start()
            else:
                try: nube.borrar_todo() if self.path.endswith("borrar") else nube.salir()
                except (OSError, ValueError): return self.enviar(502, b"", "text/plain")
                with LOCK: ESTADO.update(nube=None, v=ESTADO["v"] + 1)
            return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/actualizar":  # botón «Actualizar» (arriba a la derecha): busca, baja e instala ya (o al salir de partida)
            with LOCK: ESTADO["nueva"] = {**(ESTADO.get("nueva") or {}), "estado": "Buscando la versión nueva…"}; ESTADO["v"] += 1
            threading.Thread(target=buscar_version, daemon=True).start(); return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/abrir":  # un segundo arranque del .exe: la ventana la abre (o trae al frente) este proceso
            abrir(URL[0]); return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/descargar":  # «Descargar mis partidas»: con tu key o tu código de acceso, en su hilo
            encolar(0, gui.RAW, gui.CUENTA[0]); return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/acceso":
            try: gui.guardar_acceso(json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200)))["token"])
            except (ValueError, KeyError, TypeError, OSError): return self.enviar(400, b"", "text/plain")
            with LOCK: ESTADO.update(descarga="Código guardado. Ya puedes descargar tus partidas.", conectado=True, v=ESTADO["v"] + 1)
            threading.Thread(target=primera_vez, daemon=True).start()  # con el cliente abierto, empieza a bajar sola
            return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/coach":  # F12: crear un código (si eres coach), usar uno (alumno) o quitarlo
            try: d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 1000))); acc = d.get("accion")
            except (ValueError, TypeError, AttributeError): return self.enviar(400, b"", "text/plain")
            try:
                if acc == "crear": res = {"codigo": gui.codigo_coach(d.get("texto"), int(d.get("tope")))}
                elif acc == "usar": res = {"regla": gui.guardar_coach(d.get("codigo"))}
                elif acc == "quitar": gui.COACH_F.unlink(missing_ok=True); res = {}
                else: return self.enviar(400, b"", "text/plain")
            except (ValueError, TypeError): return self.enviar(400, json.dumps({"error": "Revisa el código o la regla."}).encode(), "application/json")
            if acc != "crear":
                with LOCK: ESTADO.update(coach=gui.coach(), v=ESTADO["v"] + 1)
                threading.Thread(target=refrescar, daemon=True).start()
            return self.enviar(200, json.dumps(res, ensure_ascii=False).encode(), "application/json")
        if self.path == "/api/sirvio":  # una respuesta por partida: sí / no / no los vi
            try: v = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 100))).get("valor")
            except (ValueError, TypeError, AttributeError): v = None
            if v not in SIRVIO: return self.enviar(400, b"", "text/plain")
            with LOCK:
                if (ESTADO.get("fin") or {}).get("sirvio"): return self.enviar(409, b"", "text/plain")
                SIRVIO[v] += 1; ESTADO.update(fin={**(ESTADO.get("fin") or {}), "sirvio": v}, v=ESTADO["v"] + 1)
            if (poco := gui.contar_sirvio(v)) is not None and poco != ESTADO["ajustes"].get("franja_poco"):  # dos «no»: Sombra habla 1 vez
                aj = gui.guardar_ajuste("franja_poco", poco)
                with LOCK: ESTADO.update(ajustes=aj, v=ESTADO["v"] + 1)
            return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/cuenta":  # tu Riot ID y región, para usar Racha sin el cliente de LoL abierto
            try: d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 300)))
            except (ValueError, TypeError): return self.enviar(400, b"", "text/plain")
            ok, msg = buscar_cuenta(str(d.get("riot_id") or ""), str(d.get("region") or ""))
            return self.enviar(200 if ok else 409, json.dumps({"ok": ok, "mensaje": msg}).encode(), "application/json")
        if self.path == "/api/runas":  # importar la página de runas cuando pulsas un botón (un estilo, o la de la build)
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 300)))
                champ, pos, estilo = str(d["champ"]), str(d["pos"]), str(d["estilo"]) if d.get("estilo") else None
                b = build_para(champ, pos) or {}
                pag = None
                if d.get("rival") and not estilo:  # la página del matchup (muchas partidas Master+), si hay datos
                    try: import matchups; pag = (matchups.para_ficha(champ, pos, str(d["rival"])) or {}).get("pagina")
                    except Exception: pag = None  # sin datos de matchup: la página de la build
            except (ValueError, KeyError, TypeError): return self.enviar(400, b"", "text/plain")
            if estilo:  # un estilo de la tarjeta: del matchup o de la build
                mp = ESTADO.get("mi_pick") or {}
                x = runas_de(mp if (mp.get("champ"), mp.get("pos")) == (champ, pos) else {"champ": champ, "pos": pos, "build": b}, estilo)
                if not x: return self.enviar(409, json.dumps({"ok": False, "mensaje": "Ese estilo ya no está en tus datos."}).encode(), "application/json")
                nom, pag, _ = x
            else: nom, pag = champ + (f" vs {d['rival']}" if pag else ""), pag or b.get("pagina_ids")
            ok, msg = companion.importar_runas(nom, pag)
            if ok:  # tu elección manda: Racha ya no las cambia sola en esta selección y la recuerda para la próxima
                with LOCK: RUNAS["hechos"].add(f"{champ}|{pos}"); RUNAS["puesta"] = firma_runas(pag); ESTADO.update(runas_auto={"mensaje": msg, "estilo": estilo}, v=ESTADO["v"] + 1)
                if estilo: elegidas(champ, pos, estilo)
            return self.enviar(200 if ok else 409, json.dumps({"ok": ok, "mensaje": msg}).encode(), "application/json")
        if self.path in ("/api/reporte", "/api/invitar"):
            try:
                d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 6000)))
                a, b = str(d.get("texto") or d.get("nombre") or "").strip(), str(d.get("vista") or d.get("email") or "").strip()
            except (ValueError, TypeError, AttributeError): return self.enviar(400, b"", "text/plain")
            if not a: return self.enviar(400, b"", "text/plain")
            threading.Thread(target=reportar if self.path == "/api/reporte" else invitar, args=(a, b), daemon=True).start()
            return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/recargar":  # Ajustes_Vino «Recargar»: vuelve a leer tus partidas del disco, con aviso
            def recargar():
                with LOCK: ESTADO.update(descarga="Recalculando tus estadísticas…", v=ESTADO["v"] + 1)
                refrescar()
                with LOCK: ESTADO.update(descarga="Listo: tus estadísticas están al día.", v=ESTADO["v"] + 1)
            threading.Thread(target=recargar, daemon=True).start(); return self.enviar(200, b"{}", "application/json")
        if self.path not in ("/api/autoarranque", "/api/ajuste", "/api/mover_franja"):
            try: self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096))  # como el 403: sin leer, Windows corta
            except (ValueError, OSError): pass
            return self.enviar(404, b"", "text/plain")
        try: d = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200))); on = d["on"]
        except (ValueError, KeyError, TypeError): return self.enviar(400, b"", "text/plain")
        if self.path in ("/api/autoarranque", "/api/mover_franja") and not isinstance(on, bool): return self.enviar(400, b"", "text/plain")
        if self.path == "/api/mover_franja":  # Ajustes > Mover la franja: se muestra y se puede arrastrar; se guarda sola al soltar
            with LOCK: ESTADO.update(mover_franja=time.time() if on else False, v=ESTADO["v"] + 1)
            if on: threading.Timer(MOVER_S, apagar_mover, args=(ESTADO["mover_franja"],)).start()
            return self.enviar(200, b"{}", "application/json")
        if self.path == "/api/ajuste":  # guardar_ajuste valida cada clave (booleano, o la lista blanca de franja_pos)
            try: a = gui.guardar_ajuste(d.get("clave"), on)
            except (ValueError, OSError): return self.enviar(400, b"", "text/plain")
            with LOCK: ESTADO.update(ajustes=a, v=ESTADO["v"] + 1)
            def subir(clave=d.get("clave")):  # tus ajustes también van a la nube; la tabla del grupo se pide de nuevo al cambiarla
                sync_nube()
                if clave == "grupo": BAJADA[0] = 0; builds_del_backend()
            threading.Thread(target=subir, daemon=True).start()
            return self.enviar(200, json.dumps(a).encode(), "application/json")
        a = autoarranque(on)
        with LOCK: ESTADO.update(autoarranque=a, v=ESTADO["v"] + 1)
        self.enviar(200, json.dumps({"on": a}).encode(), "application/json")


def abrir(url, foco=True):
    """La ventana de Racha (ventana.py: Edge --app con perfil propio en datos/edge); sin Edge, el navegador."""
    if not ventana.abrir(url, gui.REPO / "datos" / "edge", foco): webbrowser.open(url)


def pedir_abrir(url):
    """Pide al Racha que ya corre que abra su ventana (él es el dueño del proceso de Edge)."""
    try: urllib.request.urlopen(urllib.request.Request(url + "api/abrir", b"{}", {"X-HTC": "1", "Content-Type": "application/json"}), timeout=5)
    except OSError: pass


def demo(q):
    """Lo mismo que el --demo de companion_gui: champ select de la fixture con tus datos."""
    fx = gui.REPO / "scripts" / "fixtures" / "champselect" / "session.json"
    pos, ids = companion.rivales(json.loads(fx.read_text())) if fx.exists() else ("MIDDLE", [])
    m = companion.nombres(); rivales = [m.get(i) for i in ids] or ["Zed"]
    q.put(("fase", "ChampSelect")); q.put(("draft", pos, gui.recomendaciones(pos, rivales[:1])))
    vivo = gui.REPO / "scripts" / "fixtures" / "vivo" / "allgamedata.json"  # luego la partida y el fin, de la foto en vivo
    if not vivo.exists() or not (mf := companion.meta_fase(d := json.loads(vivo.read_text(encoding="utf-8")))): return
    time.sleep(8); q.put(("fase", "InProgress")); q.put(("meta", mf))
    time.sleep(8); q.put(("fase", "EndOfGame")); q.put(("fin", companion.resumen_fin(d)))


def otro_htc():
    """URL del HTC que ya corre (responde /api/estado), o None."""
    try:
        url = f"http://127.0.0.1:{int(PUERTO.read_text())}/"
        with urllib.request.urlopen(url + "api/estado", timeout=1) as r: return url if r.status == 200 else None
    except (OSError, ValueError): return None


class Servidor(http.server.ThreadingHTTPServer):
    allow_reuse_address = False  # en Windows SO_REUSEADDR deja tomar un puerto que otro programa está usando


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--franja"]:  # el proceso hijo de la franja (franja.py): ni servidor ni instancia única
        import franja; return franja.main(argv[1:])
    unico = not ({"--demo", "--no-abrir"} & set(argv))  # las pruebas y la demo no tocan al HTC real
    if unico and (url := otro_htc()):
        if "--fondo" not in argv: pedir_abrir(url)
        return
    if unico and ventana.limpiar_viejas() and "--fondo" in argv: argv = [a for a in argv if a != "--fondo"]  # venía de 0.14–0.16 con ventana: se reabre
    srv = None
    if unico:  # el puerto de la vez anterior: una ventana que quedó abierta (actualización, reinicio) se reconecta sola
        try: srv = Servidor(("127.0.0.1", int(PUERTO.read_text())), H)
        except (OSError, ValueError): pass
    srv = srv or Servidor(("127.0.0.1", 0), H); url = f"http://127.0.0.1:{srv.server_port}/"
    # la versión instalada sigue en segundo plano al cerrar la ventana: si no, en partida no había franja (lo vio el usuario,
    # 2026-11-12: cerró la ventana en champ select y Racha se apagó). Desde el código, cerrar la ventana sigue cerrando todo.
    URL[0], FONDO[0] = url, "--fondo" in argv or (getattr(sys, "frozen", False) and unico)
    if "--fondo" in argv: VIVO[0] = 0  # aún no hay ventana: si el cliente ya está abierto, la primera fase la abre
    ESTADO["autoarranque"] = autoarranque(); ESTADO["nube"] = nube_publica()
    if unico:
        try: PUERTO.parent.mkdir(parents=True, exist_ok=True); PUERTO.write_text(str(srv.server_port))
        except OSError: pass
    if unico: gui.rescatar_anidadas()  # antes de refrescar: tus partidas que quedaron en cuentas/*/cuentas/
    q = queue.Queue()
    threading.Thread(target=bombear, args=(q,), daemon=True).start()
    threading.Thread(target=refrescar, daemon=True).start()
    if unico: threading.Thread(target=precargar, daemon=True).start()
    if "--demo" not in argv: threading.Thread(target=vigilar_cuenta, args=(q,), daemon=True).start()
    if unico:  # solo el Racha real: ni la demo ni las pruebas salen a internet ni descargan
        threading.Thread(target=vigilar_version, daemon=True).start(); threading.Thread(target=bajador, daemon=True).start()
        threading.Thread(target=vigilar_parche, daemon=True).start()  # patch notes: lo que te afecta
        threading.Thread(target=primera_vez, daemon=True).start()  # lo primero al abrir: tu historial completo, si falta
    threading.Thread(target=demo if "--demo" in argv else gui.trabajador, args=(q,), daemon=True).start()
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(url, flush=True)
    if "--fondo" not in argv and "--no-abrir" not in argv: abrir(url)
    seguir = lambda: FONDO[0] or time.time() - VIVO[0] < 60  # la ventana pregunta cada 2 s: si se cerró (y no es --fondo), salimos
    if "--overlay" in argv or not ({"--demo", "--no-abrir", "--sin-overlay"} & set(argv)):
        def leer():
            with LOCK: return dict(ESTADO)
        def registrar(txt):  # si la franja truena, que quede rastro (datos/salud/franja.log)
            try:
                f = gui.REPO / "datos" / "salud" / "franja.log"; f.parent.mkdir(parents=True, exist_ok=True)
                with f.open("a", encoding="utf-8") as h: h.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {txt}\n")
            except OSError: pass
        def recibir(m):  # lo que manda el proceso de la franja
            if m[0] == "anotar" and len(m) == 3: anotar(m[1], m[2])
            elif m[0] == "guardar" and len(m) == 3: guardar_franja(m[1], m[2])
            elif m[0] == "registrar" and len(m) == 2: registrar(str(m[1])[:500])
            elif m[0] == "salud" and len(m) == 2 and isinstance(m[1], dict): guardar_salud(m[1])
            elif m[0] == "abrir" and len(m) == 2 and m[1] == "ajustes":  # botón Ajustes de la franja (Ctrl+Shift+Z)
                with LOCK: ESTADO.update(ir=["ajustes", time.time()], v=ESTADO["v"] + 1)
                abrir(URL[0])
        def caida(): gui.FRANJA_CAIDA[0] = True; registrar("franja: dos caídas, HTC sigue sin franja")  # y vuelve al sondeo de 10 s
        try: import franja; franja.vigilar(leer, recibir, seguir, registrar, caida)  # la franja en su propio proceso (fase 1 de Sombra)
        except Exception as e: registrar(f"sin franja: {e!r}")
    while seguir(): time.sleep(2)
    ventana.cerrar(); srv.shutdown()


if __name__ == "__main__":
    main()
