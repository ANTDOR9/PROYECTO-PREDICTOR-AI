"""Construye data/historial_oficial/historial.db desde los paquetes oficiales descargados.

    python src/historial_oficial/construir.py

No toca licitaciones.db ni analisis.db. Un valor que la fuente no trae queda NULL.
"""
import concurrent.futures as cf, json, re, sqlite3, sys, zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))
import extract as E
import filtro                                                  # noqa: E402
import buscar_actas as B                                             # noqa: E402
import postores as P                                                 # noqa: E402
try:                                    # procesos del estudio de mercado hallados por catálogo, no por palabras
    sys.path.insert(0, str(RAIZ / "src" / "estudio_mercado"))
    import segmento as _S                                            # noqa: E402
    DEL_ESTUDIO = {"ocds-dgv273-seacev3-" + k for k in _S.PRINCIPAL + _S.MIXTO}
except ImportError:
    DEL_ESTUDIO = set()

SALIDA = RAIZ / "data" / "historial_oficial"
DB = SALIDA / "historial.db"
VACIAS = {"de", "del", "la", "el", "y", "para", "con"}

ESQUEMA = """
CREATE TABLE procesos(
 ocid TEXT PRIMARY KEY, id_seace TEXT, nomenclatura TEXT, anio_nomenclatura INTEGER,
 fecha_convocatoria TEXT, campo_fecha_convocatoria TEXT, fecha_publicacion TEXT,
 fecha_primera_adjudicacion TEXT, fecha_actualizacion TEXT, periodo_paquete TEXT,
 entidad TEXT, entidad_id TEXT, departamento TEXT, provincia TEXT, distrito TEXT,
 tipo_proceso TEXT, categoria_compra TEXT, objeto TEXT, categoria_rubro TEXT,
 claves TEXT, coincide_en TEXT, confianza_rubro TEXT,
 valor_referencial REAL, moneda_referencial TEXT, estados_items TEXT,
 n_items INTEGER, n_items_rubro INTEGER, n_adjudicaciones INTEGER,
 n_postores INTEGER, n_postores_ocultos INTEGER, protegido_por_ley INTEGER,
 posible_duplicado INTEGER DEFAULT 0, url_origen TEXT, url_proceso TEXT, archivo_origen TEXT);
CREATE TABLE items(ocid TEXT, item_id TEXT, posicion TEXT, descripcion TEXT, cubso_id TEXT, cubso TEXT,
 cantidad REAL, unidad TEXT, valor_total REAL, moneda TEXT, estado TEXT, del_rubro INTEGER, archivo_origen TEXT);
CREATE TABLE adjudicaciones(ocid TEXT, adjudicacion_id TEXT, fecha TEXT, monto REAL, moneda TEXT,
 archivo_origen TEXT, PRIMARY KEY(ocid, adjudicacion_id));
CREATE TABLE adjudicacion_ganadores(ocid TEXT, adjudicacion_id TEXT, proveedor_id TEXT, tipo_id TEXT, nombre TEXT);
CREATE TABLE adjudicacion_items(ocid TEXT, adjudicacion_id TEXT, item_id TEXT, posicion TEXT, descripcion TEXT,
 cubso TEXT, cantidad REAL, monto REAL, moneda TEXT, estado TEXT, del_rubro INTEGER, situacion TEXT);
CREATE TABLE contratos(ocid TEXT, contrato_id TEXT, adjudicacion_id TEXT, titulo TEXT, fecha_firma TEXT,
 monto REAL, moneda TEXT, inicio TEXT, fin TEXT);
CREATE TABLE postores(ocid TEXT, proveedor_id TEXT, tipo_id TEXT, nombre TEXT, gano INTEGER, archivo_origen TEXT,
 PRIMARY KEY(ocid, proveedor_id));
CREATE TABLE duplicados(nomenclatura TEXT, entidad TEXT, ocid TEXT);
CREATE TABLE universo(ocid TEXT, periodo_paquete TEXT, nomenclatura TEXT, entidad TEXT, fecha_convocatoria TEXT,
 fecha_actualizacion TEXT, en_rubro INTEGER, filtro_antiguo INTEGER, rubro_solo_por_cubso INTEGER);
CREATE TABLE paquetes(archivo TEXT, procesos INTEGER, publicado TEXT);
CREATE INDEX i_uni ON universo(ocid);
CREATE INDEX i_it ON items(ocid);
CREATE INDEX i_ai ON adjudicacion_items(ocid);
CREATE INDEX i_ag ON adjudicacion_ganadores(ocid);
-- Lo que se puede sumar: sin anuladas, repetidas, reemplazadas ni dudosas. Una fila por item.
CREATE VIEW adjudicado_vigente AS SELECT p.ocid, p.nomenclatura, p.entidad, p.departamento, p.fecha_convocatoria,
 p.categoria_rubro, p.confianza_rubro, ai.adjudicacion_id, ai.item_id, ai.descripcion, ai.cantidad, ai.monto, ai.moneda
 FROM adjudicacion_items ai JOIN procesos p USING(ocid) WHERE ai.situacion='vigente';
"""


def compilar(claves):
    out = []
    for c in claves:
        toks = [t for t in c.split() if t not in VACIAS]
        out.append((c, [re.compile(rf"\b{re.escape(t)}(?:es|s)?\b") for t in toks]))
    return out


def claves_en(texto, pats, excluir):
    """[(clave, cerca)] exigiendo TODOS los términos, también los cortos (tv, led)."""
    if filtro.excluido(texto, excluir):
        return []
    hall = []
    for c, ps in pats:
        ms = [[m.start() for m in p.finditer(texto)] for p in ps]
        if all(ms):
            # "cerca": todos los términos dentro de una ventana corta, no repartidos en el texto
            cerca = any(all(any(abs(x - a) <= 30 for x in m) for m in ms[1:]) for a in ms[0])
            hall.append((c, cerca))
    return hall


def tipo_id(i):
    s = (i or "").replace("PE-RUC-", "")
    if re.fullmatch(r"(10|15|16|17|20)\d{9}", s): return s, "RUC"
    if re.fullmatch(r"[A-Za-z]{10}", s): return s, "OCULTO_POR_LA_FUENTE"
    if re.fullmatch(r"\d{5,8}", s): return s, "CODIGO_INTERNO_SEACE"    # consorcios
    return s, "OTRO"


def anio_nom(n):
    m = re.search(r"-(20[0-3]\d)(?=[-/ ]|$)", n or "")
    return int(m.group(1)) if m else None


def dia(s): return (s or "")[:10] or None


def fechas(t):
    """(convocatoria, campo usado, publicación). Contrastado con SEACE: tenderPeriod.startDate es la etapa
    «Convocatoria» del cronograma; datePublished puede ser meses posterior en convenios y comparaciones."""
    pub, ini = dia(t.get("datePublished")), dia((t.get("tenderPeriod") or {}).get("startDate"))
    if ini: return ini, "tender.tenderPeriod.startDate", pub
    return pub, "tender.datePublished" if pub else None, pub


BUENOS = {"CONTRATADO", "CONSENTIDO", "ADJUDICADO"}
SIN_EFECTO = ("NULO", "DESIERTO", "CANCELADO", "RETROTRAIDO", "DEJAR_SIN_EFECTO")


def situacion_adjudicaciones(con):
    """Marca cada item adjudicado: vigente / sin_efecto / repetida_por_la_fuente / reemplazada / dudosa."""
    grupos = {}
    for rid, o, a, i, est, tend in con.execute("""SELECT ai.rowid, ai.ocid, ai.adjudicacion_id, ai.item_id, ai.estado,
            (SELECT estado FROM items i WHERE i.ocid=ai.ocid AND i.item_id=ai.item_id) FROM adjudicacion_items ai""").fetchall():
        grupos.setdefault((o, i), []).append((rid, a, est, tend or ""))
    for g in grupos.values():
        reales = [x for x in g if not x[1].endswith("-99999999999")] or g
        contr = [x for x in reales if x[2] == "CONTRATADO"]
        gana = reales[0] if len(reales) == 1 else contr[0] if len(contr) == 1 else None
        for x in g:
            s = ("repetida_por_la_fuente" if x not in reales else "sin_efecto" if x[3].startswith(SIN_EFECTO)
                 else "dudosa" if x[3] not in BUENOS or gana is None else "vigente" if x is gana else "reemplazada")
            con.execute("UPDATE adjudicacion_items SET situacion=? WHERE rowid=?", (s, x[0]))


def paquete(ruta):
    cfg = E.cargar_config()
    claves = [E.normaliza(k) for k in cfg["palabras_clave"]]
    excl = [E.normaliza(k) for k in cfg.get("palabras_excluir", [])]
    pats = compilar(claves)
    larga = re.compile("|".join(sorted({re.escape(t) for c in claves for t in c.split() if t not in VACIAS and len(t) >= 4})))
    with zipfile.ZipFile(ruta) as z:
        with z.open(z.infolist()[0]) as f:
            pk = json.load(f)
    periodo = re.search(r"(\d{4}-\d{2})", ruta.name).group(1)
    uni, det = [], []
    for rec in pk["records"]:
        r = rec["compiledRelease"]; t = r.get("tender") or {}
        textos = E.textos_candidatos(r)
        # prefiltro barato: sin ninguna palabra larga no puede haber coincidencia
        util = [x for x in textos if larga.search(x)]
        hall = {}
        for x in util:
            for c, cerca in claves_en(x, pats, excl): hall[c] = hall.get(c, False) or cerca
        viejo = bool(util) and E.coincide_alguno(util, claves, excl)
        cub = False
        if not hall:
            for it in t.get("items") or []:
                x = E.normaliza((it.get("classification") or {}).get("description"))
                if x and larga.search(x) and claves_en(x, pats, excl): cub = True; break
        if not hall and r["ocid"] in DEL_ESTUDIO: hall = {"(catálogo CUBSO)": True}
        conv, campo, pub = fechas(t)
        ent = (r.get("buyer") or {})
        uni.append((r["ocid"], periodo, t.get("title"), ent.get("name"), conv, r.get("date"), int(bool(hall)), int(viejo), int(cub)))
        if hall:
            gen = E.normaliza(" ".join(p for p in (t.get("title", ""), t.get("description", "")) if p))
            det.append((r, periodo, ruta.name, pk["uri"], conv, campo, pub, hall, bool(claves_en(gen, pats, excl)), pats, excl))
    filas = [aplanar(*d) for d in det]
    return ruta.name, len(pk["records"]), pk.get("publishedDate"), uni, filas


def aplanar(r, periodo, archivo, uri, conv, campo, pub, hall, en_objeto, pats, excl):
    o = r["ocid"]; t = r.get("tender") or {}; aws = r.get("awards") or []
    def rubro(d): return int(bool(claves_en(E.normaliza(d), pats, excl)))
    its = t.get("items") or []
    dom = next((p.get("address") or {} for p in r.get("parties") or [] if "buyer" in (p.get("roles") or [])), {})
    fil = {k: [] for k in ("items", "adjudicaciones", "adjudicacion_ganadores", "adjudicacion_items", "contratos", "postores")}
    for i in its:
        v, c = i.get("totalValue") or {}, i.get("classification") or {}
        fil["items"].append((o, i.get("id"), i.get("position"), i.get("description"), c.get("id"), c.get("description"),
            i.get("quantity"), (i.get("unit") or {}).get("name"), v.get("amount"), v.get("currency"), i.get("statusDetails"), rubro(i.get("description")), archivo))
    for a in aws:
        v = a.get("value") or {}
        fil["adjudicaciones"].append((o, a.get("id"), dia(a.get("date")), v.get("amount"), v.get("currency"), archivo))
        for s in a.get("suppliers") or []:
            i, k = tipo_id(s.get("id"))
            fil["adjudicacion_ganadores"].append((o, a.get("id"), i, k, None if k.startswith("OCULTO") else s.get("name")))
        for i in a.get("items") or []:
            v = i.get("totalValue") or {}
            fil["adjudicacion_items"].append((o, a.get("id"), i.get("id"), i.get("position"), i.get("description"),
                (i.get("classification") or {}).get("description"), i.get("quantity"), v.get("amount"), v.get("currency"), i.get("statusDetails"), rubro(i.get("description")), None))
    for c in r.get("contracts") or []:
        v, p = c.get("value") or {}, c.get("period") or {}
        fil["contratos"].append((o, c.get("id"), c.get("awardID"), c.get("title"), dia(c.get("dateSigned")), v.get("amount"), v.get("currency"), dia(p.get("startDate")), dia(p.get("endDate"))))
    # postores: ids crudos (postores.participantes se queda solo con dígitos y convertiría un
    # identificador enmascarado en una empresa inexistente)
    pos = {}
    for lista, g in ((t.get("tenderers") or [], 0), ([p for p in r.get("parties") or [] if "tenderer" in (p.get("roles") or [])], 0),
                     ([s for a in aws for s in a.get("suppliers") or []], 1)):
        for s in lista:
            i, k = tipo_id(s.get("id")); q = pos.get(i)
            pos[i] = (o, i, k, None if k.startswith("OCULTO") else s.get("name"), max(g, q[4] if q else 0), archivo)
    fil["postores"] = list(pos.values())
    ocultos = sum(x[2].startswith("OCULTO") for x in pos.values())
    vr = t.get("value") or {}
    n_rub = sum(x[11] for x in fil["items"])
    # baja: términos dispersos en el texto, o instrumento de laboratorio con pantalla táctil
    conf = "alta" if any(hall.values()) and B.categoria(B.texto_de(r)) != "INSTRUMENTO" else "baja"
    proc = (o, E.id_seace(o), t.get("title"), anio_nom(t.get("title")), conv, campo, pub,
        min((x[2] for x in fil["adjudicaciones"] if x[2]), default=None), r.get("date"), periodo,
        (r.get("buyer") or {}).get("name"), (r.get("buyer") or {}).get("id"), dom.get("department"), dom.get("region"), dom.get("locality"),
        E.tipo_de_proceso(t.get("title"), t), t.get("mainProcurementCategory"), B.descripcion(r), B.categoria(B.texto_de(r)),
        "; ".join(sorted(hall)), "objeto" if en_objeto else "solo_items", conf,
        vr.get("amount"), vr.get("currency"), "; ".join(sorted({i.get("statusDetails") or "" for i in its})),
        len(its), n_rub, len(aws), len(pos) - ocultos, ocultos, int(bool(t.get("hasTenderInformationProtectedByLaw"))),
        0, uri, E.enlace_proceso(o, t.get("title"), ""), archivo)
    return r.get("date") or "", o, proc, fil


def main(db=None):
    db = Path(db) if db else DB
    zips = sorted((SALIDA / "crudos").glob("*.json.zip"))
    tmp = db.with_suffix(".construyendo"); tmp.unlink(missing_ok=True)
    con = sqlite3.connect(tmp); con.executescript(ESQUEMA)
    mejor, uni_mejor, repetidos = {}, {}, 0
    with cf.ProcessPoolExecutor(4) as ex:
        for nom, n, pub, uni, filas in ex.map(paquete, zips):
            con.execute("INSERT INTO paquetes VALUES(?,?,?)", (nom, n, pub))
            for u in uni:                       # dedup por ocid: queda la entrega más reciente
                if u[0] in uni_mejor: repetidos += 1
                if u[0] not in uni_mejor or u[5] > uni_mejor[u[0]][5]: uni_mejor[u[0]] = u
            for d in filas:
                if d[1] not in mejor or d[0] > mejor[d[1]][0]: mejor[d[1]] = d
            print(nom, n, "rubro:", len(filas), flush=True)
    q = lambda k: f"INSERT INTO {k} VALUES({','.join('?' * len(con.execute(f'PRAGMA table_info({k})').fetchall()))})"
    con.executemany(q("universo"), uni_mejor.values())
    for _, o, proc, fil in mejor.values():
        if not uni_mejor[o][6]: continue
        con.execute(q("procesos"), proc)
        for k, v in fil.items(): con.executemany(q(k), v)
    con.execute("""INSERT INTO duplicados SELECT nomenclatura,entidad,ocid FROM procesos WHERE (nomenclatura,entidad) IN
        (SELECT nomenclatura,entidad FROM procesos GROUP BY 1,2 HAVING COUNT(*)>1)""")
    con.execute("UPDATE procesos SET posible_duplicado=1 WHERE ocid IN (SELECT ocid FROM duplicados)")
    situacion_adjudicaciones(con)
    con.commit()
    print("universo", len(uni_mejor), "ocid repetidos entre paquetes", repetidos, "rubro", con.execute("SELECT COUNT(*) FROM procesos").fetchone())
    con.close(); tmp.replace(db)


if __name__ == "__main__":
    import argparse
    _a = argparse.ArgumentParser(); _a.add_argument("--salida"); main(_a.parse_args().salida)
