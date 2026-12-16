// Racha · extras (todo gratis, D1): builds compartidas, invitaciones, reportes privados y métricas anónimas.
// Admin = quien entra con un código cuyo nombre, o una sesión de Google cuyo correo, está en el secreto ADMINS.

import {usuarioDeSesion, sha256} from "./cuenta.js";

const json = (cuerpo, status = 200) => new Response(JSON.stringify(cuerpo), {status, headers: {"content-type": "application/json; charset=utf-8"}});
const ahora = () => Math.floor(Date.now() / 1000);
const lista = s => (s || "").split(",").map(x => x.trim().toLowerCase()).filter(Boolean);
const CLAVE = /^[A-Za-z' .&]{2,30}\|[A-Z]{3,7}$/;  // «Campeón|POSICIÓN»
const CLAVE_M = /^([A-Za-z' .&]{2,30}\|[A-Z]{3,7}\|[A-Za-z' .&]{2,30}|_parches)$/;  // «Campeón|POSICIÓN|Rival»
const NOMBRE = /^[a-z0-9_-]{2,24}$/;
const EMAIL = /^[a-z0-9._%+-]{1,64}@[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})*\.[a-z]{2,24}$/;  // con dominio y TLD: «a@b» no pasa

export async function limite(env, clave, max, segundos) {
  // true si `clave` ya pasó de `max` usos en la ventana actual de `segundos`; cuenta este uso
  if (!env.DB) return false;
  const ventana = Math.floor(Date.now() / 1000 / segundos) * segundos;
  const f = await env.DB.prepare("INSERT INTO limites (clave, ventana, n) VALUES (?, ?, 1) ON CONFLICT(clave, ventana) DO UPDATE SET n = n + 1 RETURNING n")
    .bind(clave, ventana).first();
  if (Math.random() < .02) await env.DB.prepare("DELETE FROM limites WHERE ventana < ?").bind(ventana - 86400).run();  // limpieza ocasional
  return !!f && f.n > max;
}

export async function codigoInvitado(token, env) {
  // nombre del invitado (D1) dueño de este código, o null
  if (!token || !env.DB || !/^[A-Za-z0-9_-]{6,64}$/.test(token)) return null;
  const f = await env.DB.prepare("SELECT nombre FROM invitados WHERE codigo = ?").bind(token).first();
  return f ? f.nombre : null;
}

export async function correoInvitado(email, env) {
  if (!email || !env.DB) return false;
  return !!await env.DB.prepare("SELECT 1 AS si FROM invitados WHERE lower(email) = lower(?)").bind(email).first();
}

async function quien(request, env, quienEs) {
  // {id, admin} de quien llama (código de ACCESOS, código de D1 o sesión de Google), o null
  const admins = lista(env.ADMINS), tok = request.headers.get("x-racha-token");
  const nombre = quienEs(tok, env.ACCESOS);  // solo los códigos del secreto ACCESOS pueden ser admin
  if (nombre) return {id: "c:" + nombre, admin: admins.includes(nombre.toLowerCase())};
  const invitado = await codigoInvitado(tok, env);
  if (invitado) return {id: "i:" + invitado, admin: false};
  const sub = await usuarioDeSesion(request, env);
  if (!sub) return null;
  const u = await env.DB.prepare("SELECT email FROM usuarios WHERE google_sub = ?").bind(sub).first();
  return {id: "g:" + sub, admin: !!u && admins.includes(String(u.email).toLowerCase())};
}

function codigoNuevo() {
  const b = new Uint8Array(12); crypto.getRandomValues(b);
  return [...b].map(x => x.toString(16).padStart(2, "0")).join("");
}

async function cuerpo(request) { try { return await request.json(); } catch { return undefined; } }

export async function extra(request, env, url, quienEs) {
  // Rutas /v1/builds, /v1/reporte, /v1/ping y /v1/admin/…; null si no son de aquí
  const ruta = url.pathname, m = request.method, DB = env.DB;
  if (!/^\/v1\/(builds|matchups|reporte|ping|admin|grupo)(\/|$)/.test(ruta)) return null;
  const q = await quien(request, env, quienEs);
  if (!q) return json({error: "código de acceso inválido"}, 401);

  if (ruta === "/v1/grupo" && m === "GET") {  // tabla del grupo: solo quien la activó en Ajustes (ajustes.grupo = true)
    const {results: us} = await DB.prepare("SELECT google_sub, riot_id FROM usuarios WHERE json_extract(ajustes, '$.grupo') = 1 AND riot_id IS NOT NULL LIMIT 50").bind().all();
    const semana = Date.now() - 7 * 864e5, out = [];
    for (const u of us || []) {
      const {results: rs} = await DB.prepare("SELECT ts, resumen FROM resumenes WHERE google_sub = ? AND (cuenta IS NULL OR cuenta = ?) ORDER BY ts DESC LIMIT 20").bind(u.google_sub, u.riot_id).all();  // solo la cuenta principal
      const ps = (rs || []).map(r => ({ts: r.ts, ...JSON.parse(r.resumen)}));
      const sem = ps.filter(p => p.ts >= semana), sc = ps.map(p => p.score).filter(x => typeof x === "number");
      out.push({riot_id: u.riot_id, yo: q.id === "g:" + u.google_sub, semana: [sem.filter(p => p.win).length, sem.length],
                ultimas: [ps.filter(p => p.win).length, ps.length], score: sc.length ? Math.round(sc.reduce((a, b) => a + b, 0) / sc.length) : null});
    }
    out.sort((a, b) => (b.ultimas[1] ? b.ultimas[0] / b.ultimas[1] : 0) - (a.ultimas[1] ? a.ultimas[0] / a.ultimas[1] : 0));
    return json(out);
  }
  if (ruta === "/v1/builds" && m === "GET") {
    const {results} = await DB.prepare("SELECT clave, ts FROM builds ORDER BY clave").bind().all();
    return json(results || []);
  }
  if (ruta === "/v1/builds/_todas" && m === "GET") {  // builds.bajar: las ~220 del ladder en una consulta, no una por clave
    const {results} = await DB.prepare("SELECT clave, datos, ts FROM builds ORDER BY clave").bind().all();
    return json((results || []).map(r => ({clave: r.clave, ts: r.ts, datos: JSON.parse(r.datos)})));
  }
  if (ruta.startsWith("/v1/builds/") && m === "GET") {
    let clave; try { clave = decodeURIComponent(ruta.slice(11)); } catch { return json({error: "sin build todavía"}, 404); }
    const f = CLAVE.test(clave) && await DB.prepare("SELECT datos, ts FROM builds WHERE clave = ?").bind(clave).first();
    return f ? json({clave, ts: f.ts, datos: JSON.parse(f.datos)}) : json({error: "sin build todavía"}, 404);
  }
  if (ruta === "/v1/matchups/_todas" && m === "GET") {  // matchups.bajar: los del rastreo Master+ en una consulta
    const {results} = await DB.prepare("SELECT clave, datos, ts FROM matchups ORDER BY clave").bind().all();
    return json((results || []).map(r => ({clave: r.clave, ts: r.ts, datos: JSON.parse(r.datos)})));
  }
  const anon = (await sha256("racha:" + q.id)).slice(0, 16);  // para los límites: no se guarda quién es
  if (ruta === "/v1/reporte" && m === "POST" && await limite(env, "reporte:" + anon, 10, 86400)) return json({error: "ya mandaste muchos reportes hoy"}, 429);
  if (ruta === "/v1/ping" && m === "POST" && await limite(env, "ping:" + anon, 3, 3600)) return json({ok: true, ignorado: true});
  if (ruta === "/v1/reporte" && m === "POST") {  // privado: solo lo lee el admin; no guarda quién lo mandó
    const d = await cuerpo(request) || {};
    const s = v => String(v || "").slice(0, 40);
    const texto = String(d.texto || "").trim();
    if (!texto || texto.length > 4000) return json({error: "escribe qué pasó (máx. 4000 letras)"}, 400);
    const n = await DB.prepare("SELECT COUNT(*) AS n FROM reportes WHERE ts > ?").bind(ahora() - 86400).first();
    if (n && n.n >= 200) return json({error: "demasiados reportes hoy"}, 429);  // tope para no llenar el plan gratis
    await DB.prepare("INSERT INTO reportes (ts, version, vista, fase, texto) VALUES (?, ?, ?, ?, ?)").bind(ahora(), s(d.version), s(d.vista), s(d.fase), texto).run();
    return json({ok: true});
  }
  if (ruta === "/v1/ping" && m === "POST") {  // métricas opt-in: solo contadores por día/versión/región, sin identidad
    const d = await cuerpo(request) || {};
    const version = /^\d+\.\d+\.\d+$/.test(d.version || "") ? d.version : "?";
    const region = /^[a-z0-9]{2,5}$/.test(d.region || "") ? d.region : "?";
    const b = k => d[k] ? 1 : 0, n = k => Math.max(0, Math.min(20, Math.floor(Number(d[k]) || 0)));  // F5: contadores chicos, nunca texto
    await DB.prepare("INSERT INTO metricas (dia, version, region, usos, overlay, champ_select, revision, avisos, partidas_con_aviso, sirvio_si, sirvio_no, sirvio_no_vi, sombra) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?) " +
      "ON CONFLICT(dia, version, region) DO UPDATE SET usos = usos + 1, overlay = overlay + excluded.overlay, champ_select = champ_select + excluded.champ_select, " +
      "revision = revision + excluded.revision, avisos = avisos + excluded.avisos, partidas_con_aviso = partidas_con_aviso + excluded.partidas_con_aviso, " +
      "sirvio_si = sirvio_si + excluded.sirvio_si, sirvio_no = sirvio_no + excluded.sirvio_no, sirvio_no_vi = sirvio_no_vi + excluded.sirvio_no_vi, sombra = sombra + excluded.sombra")
      .bind(new Date().toISOString().slice(0, 10), version, region, b("overlay"), b("champ_select"), b("revision"), n("avisos"), n("avisos") > 0 ? 1 : 0,
            n("sirvio_si"), n("sirvio_no"), n("sirvio_no_vi"), b("sombra")).run();  // sombra: jugó con la franja Sombra encendida
    return json({ok: true});
  }

  if (!ruta.startsWith("/v1/admin/") && !(["/v1/builds", "/v1/matchups"].includes(ruta) && m === "PUT")) return json({error: "no existe"}, 404);
  if (!q.admin) return json({error: "solo el admin"}, 403);
  if (ruta === "/v1/builds" && m === "PUT") {  // builds.py --subir: {«Campeón|POS»: datos, …}
    const d = await cuerpo(request);
    const pares = d && typeof d === "object" && !Array.isArray(d) ? Object.entries(d) : null;
    if (!pares || pares.length > 300 || !pares.every(([k, v]) => CLAVE.test(k) && JSON.stringify(v).length < 20000)) return json({error: "builds inválidas"}, 400);
    const t = ahora();  // en lote: D1 gratis corta cerca de 50 consultas sueltas por invocación
    await DB.batch(pares.map(([k, v]) => DB.prepare("INSERT OR REPLACE INTO builds (clave, datos, ts) VALUES (?, ?, ?)").bind(k, JSON.stringify(v), t)));
    return json({ok: true, n: pares.length});
  }
  if (ruta === "/v1/matchups" && m === "PUT") {  // matchups.py --subir: {«Campeón|POS|Rival»: resumen, «_parches»: […]}
    const d = await cuerpo(request);
    const pares = d && typeof d === "object" && !Array.isArray(d) ? Object.entries(d) : null;
    if (!pares || pares.length > 300 || !pares.every(([k, v]) => CLAVE_M.test(k) && JSON.stringify(v).length < 20000)) return json({error: "matchups inválidos"}, 400);
    const t = ahora();
    await DB.batch(pares.map(([k, v]) => DB.prepare("INSERT OR REPLACE INTO matchups (clave, datos, ts) VALUES (?, ?, ?)").bind(k, JSON.stringify(v), t)));
    return json({ok: true, n: pares.length});
  }
  if (ruta === "/v1/admin/invitados" && m === "GET") {
    const {results} = await DB.prepare("SELECT nombre, email, creado FROM invitados ORDER BY creado").bind().all();
    return json(results || []);  // los códigos no se vuelven a mostrar
  }
  if (ruta === "/v1/admin/invitados" && m === "POST") {
    const d = await cuerpo(request) || {};
    const nombre = String(d.nombre || "").trim().toLowerCase(), email = d.email ? String(d.email).trim().toLowerCase() : null;
    if (!NOMBRE.test(nombre) || (email && !EMAIL.test(email))) return json({error: "nombre (2–24 letras, números, - o _) o correo inválidos"}, 400);
    if (await DB.prepare("SELECT 1 AS si FROM invitados WHERE nombre = ?").bind(nombre).first()) return json({error: "ya existe ese nombre"}, 409);
    const codigo = codigoNuevo();
    await DB.prepare("INSERT INTO invitados (nombre, codigo, email, creado) VALUES (?, ?, ?, ?)").bind(nombre, codigo, email, ahora()).run();
    return json({nombre, email, codigo});
  }
  if (ruta.startsWith("/v1/admin/invitados/") && m === "DELETE") {
    let nombre; try { nombre = decodeURIComponent(ruta.slice(20)); } catch { return json({error: "no existe"}, 404); }
    const inv = await DB.prepare("SELECT email FROM invitados WHERE nombre = ?").bind(nombre).first();
    if (inv && inv.email && !lista(env.GOOGLE_EMAILS).includes(String(inv.email).toLowerCase()))  // su sesión de Google ya no vale
      await DB.prepare("DELETE FROM sesiones WHERE google_sub IN (SELECT google_sub FROM usuarios WHERE lower(email) = lower(?))").bind(inv.email).run();
    await DB.prepare("DELETE FROM invitados WHERE nombre = ?").bind(nombre).run();
    return json({ok: true});
  }
  if (ruta === "/v1/admin/reportes" && m === "GET") {
    const {results} = await DB.prepare("SELECT id, ts, version, vista, fase, texto FROM reportes ORDER BY id DESC LIMIT 200").bind().all();
    return json(results || []);
  }
  if (ruta.startsWith("/v1/admin/reportes/") && m === "DELETE") {
    await DB.prepare("DELETE FROM reportes WHERE id = ?").bind(Number(ruta.slice(19)) || 0).run();
    return json({ok: true});
  }
  if (ruta === "/v1/admin/metricas" && m === "GET") {
    const {results} = await DB.prepare("SELECT * FROM metricas WHERE dia >= ? ORDER BY dia DESC").bind(new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10)).all();
    return json(results || []);
  }
  return json({error: "no existe"}, 404);
}
