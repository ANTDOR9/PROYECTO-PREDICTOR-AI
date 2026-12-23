"""Concilia historial.db con la referencia (436) y con la tabla postores de analisis.db (88).

Lo que no está en los paquetes 2023-2026 se consulta uno a uno en la API oficial (con caché).
Escribe conciliacion_436.csv, excluidos_de_la_referencia.csv, conciliacion_postores.csv y conciliacion.json
"""
import collections as C, csv, json, sqlite3, time
import construir as K
import descargar as D

S = K.SALIDA
CACHE = S / "consultas_api"
PRE = K.E.PREFIJO_OCID


def api(ocid):
    CACHE.mkdir(exist_ok=True); f = CACHE / f"{ocid}.json"

    if not f.exists():
        r = D.requests.get(f"{D.BASE}/record/{ocid}?format=json", headers=D.CAB, timeout=40)
        time.sleep(0.6)
        if r.status_code == 404: return None
        r.raise_for_status(); f.write_text(r.text, encoding="utf-8")
    rs = json.loads(f.read_text(encoding="utf-8")).get("records") or []
    return rs[0]["compiledRelease"] if rs else None


def ficha(r):
    """Los campos a comparar, de un compiledRelease."""
    conv = K.fechas(r.get("tender") or {})[0]
    _, _, p, f = K.aplanar(r, "", "api", "", conv, "", None, {}, False, [], [])
    return {"conv": conv, "act": K.dia(r.get("date")), "nom": p[2],
            "adj": [(a[3], a[4]) for a in f["adjudicaciones"]],
            "gan": {(g[2], g[4]) for g in f["adjudicacion_ganadores"]},
            "pos": {x[1]: x[4] for x in f["postores"] if not x[2].startswith("OCULTO")},
            "ocultos": p[29]}


def de_db(con, o):
    p = con.execute("SELECT fecha_convocatoria,fecha_actualizacion,nomenclatura,n_postores_ocultos FROM procesos WHERE ocid=?", (o,)).fetchone()
    if not p: return None
    return {"conv": p[0], "act": K.dia(p[1]), "nom": p[2], "ocultos": p[3],
            "adj": con.execute("SELECT monto,moneda FROM adjudicaciones WHERE ocid=?", (o,)).fetchall(),
            "gan": set(con.execute("SELECT proveedor_id,nombre FROM adjudicacion_ganadores WHERE ocid=?", (o,)).fetchall()),
            "pos": dict(con.execute("SELECT proveedor_id,gano FROM postores WHERE ocid=? AND tipo_id NOT LIKE 'OCULTO%'", (o,)).fetchall())}


def cmp_monto(ref, adj):
    ms = [m for m, _ in adj if m is not None]
    if ref is None: return "sin monto en ambos" if not ms else "solo en la fuente oficial"
    if not ms: return "solo en la referencia"
    if any(abs(ref - m) < 0.01 for m in ms): return "coincide" if len(ms) == 1 else "coincide con una de varias adjudicaciones"
    return "coincide con el total" if abs(sum(ms) - ref) < 0.01 else "difiere"


def guardar(nom, filas):
    with open(S / nom, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0])); w.writeheader(); w.writerows(filas)


def main():
    con = sqlite3.connect(f"file:{K.DB}?mode=ro", uri=True)
    ref = sqlite3.connect(f"file:{S / 'referencia_licitaciones.db'}?mode=ro", uri=True); ref.row_factory = sqlite3.Row
    cfg = K.E.cargar_config()
    pats = K.compilar([K.E.normaliza(k) for k in cfg["palabras_clave"]]); excl = [K.E.normaliza(k) for k in cfg["palabras_excluir"]]
    filas = []
    for r in ref.execute("SELECT * FROM licitaciones ORDER BY nomenclatura"):
        o = r["ocid"]; d = de_db(con, o); motivo = ""
        if d: sit = "en el historial nuevo"
        else:
            u = con.execute("SELECT periodo_paquete FROM universo WHERE ocid=?", (o,)).fetchone()
            x = api(o); d = ficha(x) if x else None
            pasa = bool(x) and any(K.claves_en(t, pats, excl) for t in K.E.textos_candidatos(x))
            if not x: sit, motivo = "no encontrado en la fuente oficial", "ni en los paquetes 2023-2026 ni en la API"
            elif not u: sit = "fuera de 2023-2026"; motivo = f"convocado en {d['conv']}" + ("" if pasa else "; además no es del rubro")
            else: sit, motivo = "excluido por el filtro", "ningún texto contiene completa una palabra clave (p. ej. «smart» sin «tv», «pantalla» sin «led»)"
        f = {"ocid": o, "nomenclatura": r["nomenclatura"], "entidad": r["entidad"], "objeto": (r["objeto"] or "")[:250], "situacion": sit, "motivo": motivo,
             "fecha_en_referencia": r["fecha"], "fecha_convocatoria_oficial": "", "fecha_actualizacion_oficial": "", "fecha": "", "monto_referencia": r["monto_adjudicado"],
             "montos_oficiales": "", "monto": "", "ganador_referencia": r["proveedor_ganador"], "ganadores_oficiales": "", "ganador": ""}
        if d:
            gan = {K.E.normaliza(n) for _, n in d["gan"] if n}; g = K.E.normaliza(r["proveedor_ganador"])
            f.update(fecha_convocatoria_oficial=d["conv"], fecha_actualizacion_oficial=d["act"],
                fecha="igual" if d["conv"] == r["fecha"] else "mismo año" if (d["conv"] or "")[:4] == r["fecha"][:4] else "otro año" if d["conv"] else "sin fecha oficial",
                montos_oficiales="; ".join(f"{m} {c}" for m, c in d["adj"]), monto=cmp_monto(r["monto_adjudicado"], d["adj"]),
                ganadores_oficiales="; ".join(sorted(n or "" for _, n in d["gan"])),
                ganador=("sin ganador en ambos" if not gan else "solo en la fuente oficial") if not g else "coincide" if g in gan else "solo en la referencia" if not gan else "difiere")
        filas.append(f)
    guardar("conciliacion_436.csv", filas)
    exc = [f for f in filas if f["situacion"] != "en el historial nuevo"]
    if exc: guardar("excluidos_de_la_referencia.csv", exc)
    res = {k: dict(C.Counter(f[k] for f in filas)) for k in ("situacion", "fecha", "monto", "ganador")}
    res["monto_excluido_por_filtro"] = sum(f["monto_referencia"] or 0 for f in filas if f["situacion"] == "excluido por el filtro")

    ana = sqlite3.connect(f"file:{K.RAIZ / 'data' / 'analisis.db'}?mode=ro", uri=True); ana.row_factory = sqlite3.Row
    g = C.defaultdict(list)
    for r in ana.execute("SELECT * FROM postores"): g[r["ocid"]].append(r)
    pf = []
    for i, rs in g.items():
        o = i if i.startswith("ocds-") else PRE + i; sit = "en el historial nuevo"; ambiguo = False
        if i.startswith("N:"):          # el Excel no trae código: se busca por nomenclatura + entidad
            nom, ent = i[2:].split("|", 1)
            c = [x for x, e in con.execute("SELECT ocid,entidad FROM universo WHERE nomenclatura=?", (nom,)) if K.E.normaliza(e) == K.E.normaliza(ent)]
            o = c[0] if len(c) == 1 else i; ambiguo = len(c) > 1
        d = None if o == i and i.startswith("N:") else de_db(con, o)
        if not d and o.startswith("N:"): sit = "varios candidatos, no se elige" if ambiguo else "no encontrado"
        elif not d:
            x = api(o); d = ficha(x) if x else None; sit = "consultado en la API" if d else "no encontrado"
        r = rs[0]; mio = {x["ruc"] for x in rs}; gm = {x["ruc"] for x in rs if x["gano"]}
        f = {"ocid": o, "nomenclatura": r["nomenclatura"], "situacion": sit, "fecha_en_excel": r["fecha"], "fecha_convocatoria_oficial": "", "fecha": "",
             "monto_excel": r["monto"], "montos_oficiales": "", "monto": "", "postores_excel": len(mio), "postores_oficiales": "", "ocultos": "", "en_comun": "", "postores": "", "ganador": ""}
        if d:
            of = set(d["pos"]); go = {k for k, v in d["pos"].items() if v}
            f.update(fecha_convocatoria_oficial=d["conv"], fecha="igual" if d["conv"] == r["fecha"] else "mismo año" if (d["conv"] or "")[:4] == r["fecha"][:4] else "otro año",
                montos_oficiales="; ".join(f"{m} {c}" for m, c in d["adj"]), monto=cmp_monto(r["monto"], d["adj"]), postores_oficiales=len(of), ocultos=d["ocultos"], en_comun=len(mio & of),
                postores="iguales" if mio == of else "la oficial tiene más" if mio < of else "el Excel tiene más" if of < mio else "distintos",
                ganador="iguales" if gm == go else "solo en la oficial" if not gm else "solo en el Excel" if not go else "difieren")
        pf.append(f)
    guardar("conciliacion_postores.csv", pf)
    res["postores_88"] = {k: dict(C.Counter(f[k] for f in pf)) for k in ("situacion", "fecha", "monto", "postores", "ganador")}
    (S / "conciliacion.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
