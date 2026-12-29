"""Lleva el historial oficial (historial.db) a las tablas que leen el tablero, la alerta, el predictor y el asistente.

  licitaciones.db › licitaciones     una fila por proceso; fecha = convocatoria real; monto = solo adjudicado_vigente
  analisis.db     › postores         empresas REGISTRADAS por proceso; `oferto` dice si además ofertó (Sí / No / Sin dato)
  analisis.db     › ranking_empresas recalculado con lo anterior (los datos de marca y ciudad se conservan)

Registrarse no es ofertar: el SEACE publica a todos los inscritos y la mayoría nunca presenta propuesta.
Lo que la fuente no dice queda vacío. Las dos bases se cambian en una sola transacción cada una.
"""
from __future__ import annotations

import collections, sqlite3, sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for _s in ("", "historial_oficial", "estudio_mercado", "semanal"):
    _r = str(RAIZ / "src" / _s) if _s else str(RAIZ / "src")
    if _r not in sys.path: sys.path.insert(0, _r)
import extract as E                                                  # noqa: E402
import segmento as S                                                 # noqa: E402

HIST, LIC, AN = RAIZ / "data/historial_oficial/historial.db", RAIZ / "data/licitaciones.db", RAIZ / "data/analisis.db"
PRE, BRIGHTER = "ocds-dgv273-seacev3-", "20434852375"
SUR = {"AREQUIPA", "MOQUEGUA", "TACNA", "PUNO", "CUSCO", "APURIMAC", "MADRE DE DIOS"}


def ro(p):
    c = sqlite3.connect(f"file:{Path(p).as_posix()}?mode=ro", uri=True); c.row_factory = sqlite3.Row; return c


def estado(items, monto):
    """Estado en palabras sencillas, a partir de los estados que publica el SEACE por ítem."""
    s = {x.strip() for x in (items or "").split(";") if x.strip()}
    if monto: return "Adjudicado"
    if "CONVOCADO" in s: return "En curso"
    if s & {"APELADO", "PENDIENTE_DE_REGISTRO_DE_EFECTO", "ADJUDICADO", "CONSENTIDO", "CONTRATADO"}: return "En trámite"
    if s and all(x.startswith("RETROTRAIDO") for x in s): return "En trámite"
    if "DESIERTO" in s: return "Desierto"
    return "Cancelado o nulo" if s else "Sin dato"


def precios_revisados():
    try:
        import precios
        return precios.PRECIO
    except ImportError: return {}


def procesos(h):
    """{ocid: dict} con monto vigente, ganadores y estado. Los llamados repetidos del mismo código se juntan."""
    mon, gan, cur = collections.Counter(), collections.defaultdict(list), collections.defaultdict(set)
    for r in h.execute("SELECT ocid,moneda,SUM(monto) m FROM adjudicado_vigente GROUP BY 1,2"):
        mon[r["ocid"]] += r["m"] or 0; cur[r["ocid"]].add(r["moneda"])
    for r in h.execute("""SELECT DISTINCT g.ocid,g.proveedor_id,g.tipo_id,g.nombre FROM adjudicacion_ganadores g
                          JOIN adjudicacion_items i USING(ocid,adjudicacion_id) WHERE i.situacion='vigente'"""):
        gan[r["ocid"]].append((r["proveedor_id"], r["tipo_id"], r["nombre"] or "(identidad reservada por la fuente)"))
    out = {}
    for r in h.execute("SELECT * FROM procesos"):
        d = dict(r); o = d["ocid"]; d["monto"] = mon.get(o, 0); d["monedas"] = cur.get(o, set()); d["ganadores"] = gan.get(o, [])
        d["estado"] = estado(d["estados_items"], d["monto"]); out[o] = d
    grupos = collections.defaultdict(list)
    for o, d in out.items(): grupos[(d["nomenclatura"], d["entidad"])].append(o)
    for g in grupos.values():
        if len(g) > 1:
            queda = max(g, key=lambda o: (out[o]["monto"] > 0, out[o]["fecha_actualizacion"] or ""))
            for o in g:
                if o != queda: del out[o]
    return out


def segmento_de(d):
    """'Principal' / 'Mixto' (revisados a mano en el estudio), 'Nuevo' (clasificado solo: por confirmar) o ''."""
    k = d["ocid"].replace(PRE, "")
    if k in S.PRINCIPAL: return "Principal"
    if k in S.MIXTO: return "Mixto"
    if k in S.EXCLUIDO: return ""
    return "Nuevo" if d["categoria_rubro"] == "INTERACTIVA" and d["confianza_rubro"] == "alta" else ""


def ofertas_del_estudio():
    """{(nomenclatura, ruc): 'Sí'|'No'|'En consorcio'|'Sin dato'} según las actas leídas; {} si el estudio no está en esta PC."""
    try:
        import modelo
        P, A, _, _ = modelo.construir()
        n = {p["id"]: p["nom"] for p in P}
        return {(n[a["id"]], a["ruc"]): (a["of"], a["emp"], a["gano"]) for a in A}
    except Exception as e:                                           # noqa: BLE001
        print(f"  Aviso: sin las actas del estudio ({type(e).__name__}: {e}); las ofertas quedan «Sin dato».")
        return {}


def filas_licitaciones(P, h):
    pr = precios_revisados(); cant = collections.defaultdict(list)
    for r in h.execute("SELECT ocid,descripcion,cantidad,del_rubro FROM items"): cant[r["ocid"]].append(r)
    marcas = getattr(E, "detecta_marca", None)
    for o, d in P.items():
        rub = [i for i in cant[o] if i["del_rubro"]] or cant[o]
        q = sum(i["cantidad"] or 0 for i in rub) or None
        soles = d["monto"] if d["monto"] and d["monedas"] == {"PEN"} else None
        rev = pr.get(d["nomenclatura"]); pu = None
        if segmento_de(d) == "Principal" and rev:                    # contrato leído: pantallas y precio reales
            q = rev[0]; pu = rev[2] or (soles / q if soles and q else None)
        elif soles and len(cant[o]) == 1 and q and q > 1: pu = soles / q
        yield (o, d["fecha_convocatoria"], d["entidad"], d["departamento"], d["objeto"], q, d["valor_referencial"] or None, soles,
               round(pu, 2) if pu else None, " / ".join(g[2] for g in d["ganadores"]) or None, d["estado"],
               d["url_proceso"], d["nomenclatura"], None, d["tipo_proceso"])


def filas_postores(P, h, of):
    for r in h.execute("SELECT * FROM postores"):
        d = P.get(r["ocid"])
        if not d or r["tipo_id"] != "RUC": continue                  # sin RUC (consorcio u oculto) no es una empresa identificable
        seg = segmento_de(d); cat = "INTERACTIVA" if seg else ("EXCLUIDA" if d["categoria_rubro"] == "INTERACTIVA" else d["categoria_rubro"])
        of_, _, g = of.get((d["nomenclatura"], r["proveedor_id"]), ("Sin dato", "", "No"))
        gano = int(any(x[0] == r["proveedor_id"] for x in d["ganadores"]) or g in ("Sí", "En consorcio"))
        yield (r["ocid"], d["id_seace"], int((d["fecha_convocatoria"] or "0")[:4]) or None, d["fecha_convocatoria"], cat, d["entidad"], d["departamento"],
               d["nomenclatura"], d["objeto"], r["proveedor_id"], r["nombre"], gano, d["monto"] if gano else None, "OECE", "Sí" if of_ == "En consorcio" else of_)


LIC_SQL = """CREATE TABLE licitaciones(ocid TEXT PRIMARY KEY, fecha TEXT, entidad TEXT, departamento TEXT, objeto TEXT,
 cantidad REAL, monto_referencial REAL, monto_adjudicado REAL, precio_unitario REAL, proveedor_ganador TEXT, estado TEXT, enlace TEXT,
 nomenclatura TEXT, marca_detectada TEXT, tipo_proceso TEXT)"""
POS_SQL = """CREATE TABLE postores(ocid TEXT NOT NULL, idproceso TEXT, anio INTEGER, fecha TEXT, categoria TEXT, entidad TEXT, departamento TEXT,
 nomenclatura TEXT, descripcion TEXT, ruc TEXT NOT NULL, nombre TEXT, gano INTEGER NOT NULL DEFAULT 0, monto REAL, fuente TEXT, oferto TEXT,
 PRIMARY KEY(ocid, ruc))"""


def _ranking(filas, viejo):
    """Recalcula los conteos. El puntaje y los datos de marca vienen del ranking hecho a mano: se conservan."""
    g = collections.defaultdict(list)
    for f in filas:
        if f[4] == "INTERACTIVA": g[f[9]].append(f)
    out = []
    for ruc, L in g.items():
        v = viejo.get(ruc, {}); fe = sorted(f[3] for f in L if f[3]); n, w = len(L), sum(f[11] for f in L)
        con = [f for f in L if f[14] in ("Sí", "No")]
        out.append(dict(ruc=ruc, empresa=v.get("empresa") or L[-1][10], puntaje=v.get("puntaje"), participaciones=n, adjudicadas=w,
            tasa_adjudicacion=round(w / n, 3), anios_activos=len({f[2] for f in L}), procesos_2026=sum(f[2] == 2026 for f in L),
            procesos_sur=sum(f[6] in SUR for f in L), zonas=len({f[6] for f in L}), entidades=len({f[5] for f in L}),
            primera_aparicion=fe[0] if fe else None, ultima_aparicion=fe[-1] if fe else None, marca_pantalla=v.get("marca_pantalla"),
            tipo_relacion=v.get("tipo_relacion"), ciudad=v.get("ciudad"), investigada=v.get("investigada"),
            ofertas_conocidas=sum(f[14] == "Sí" for f in L), procesos_con_acta=len(con)))
    return sorted(out, key=lambda r: (-(r["puntaje"] or 0), -r["participaciones"]))


def _cambiar(db, pasos):
    con = sqlite3.connect(db, timeout=30, isolation_level=None)
    try:
        con.execute("BEGIN IMMEDIATE")
        try: pasos(con); con.execute("COMMIT")
        except BaseException: con.execute("ROLLBACK"); raise
    finally: con.close()


def conectar(hist=HIST, lic=LIC, an=AN):
    h = ro(hist); P = procesos(h); of = ofertas_del_estudio()
    L, T = list(filas_licitaciones(P, h)), list(filas_postores(P, h, of)); h.close()
    if len(L) < 100 or len(T) < 500: raise RuntimeError(f"historial incompleto ({len(L)} procesos, {len(T)} registros): no se conecta")
    a = ro(an) if Path(an).exists() else None; viejo = {}
    if a:
        try: viejo = {r["ruc"]: dict(r) for r in a.execute("SELECT * FROM ranking_empresas")}
        except sqlite3.Error: pass
        a.close()
    R = _ranking(T, viejo)
    def p1(c):
        c.execute("DROP TABLE IF EXISTS licitaciones"); c.execute(LIC_SQL); c.executemany(f"INSERT INTO licitaciones VALUES({','.join('?' * 15)})", L)
    def p2(c):
        c.execute("DROP TABLE IF EXISTS postores"); c.execute(POS_SQL); c.executemany(f"INSERT INTO postores VALUES({','.join('?' * 15)})", T)
        for x in ("ruc", "categoria", "anio"): c.execute(f"CREATE INDEX IF NOT EXISTS idx_postores_{x} ON postores({x})")
        c.execute("DROP TABLE IF EXISTS ranking_empresas"); k = list(R[0]); c.execute(f"CREATE TABLE ranking_empresas({','.join(k)})")
        c.executemany(f"INSERT INTO ranking_empresas VALUES({','.join('?' * len(k))})", [tuple(r.values()) for r in R])
    _cambiar(lic, p1); _cambiar(an, p2)
    return {"licitaciones": len(L), "registros": len(T), "empresas": len(R), "con_oferta_conocida": sum(f[14] != "Sin dato" for f in T)}


if __name__ == "__main__":
    print(conectar())
