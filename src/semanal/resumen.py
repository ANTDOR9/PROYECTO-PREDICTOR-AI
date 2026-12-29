"""Datos del resumen semanal: compras parecidas, rivales, posición de Brighter y qué cambió desde la vez anterior."""
from __future__ import annotations

import collections, datetime as dt, json, re, sqlite3, sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for _r in ("src/ml", "src/semanal", "src"):
    if str(RAIZ / _r) not in sys.path: sys.path.insert(0, str(RAIZ / _r))
import conectar as C                                                 # noqa: E402

FOTOS = RAIZ / "data/historial_oficial/semanal/fotos"
NUEVO = "Clasificada por el programa: por confirmar"


def mercado(hist=C.HIST):
    """Compras de pantallas interactivas desde 2023: las revisadas en el estudio y las nuevas que detecta el programa."""
    h = C.ro(hist); P = C.procesos(h); pr = C.precios_revisados(); out = []
    monto = collections.defaultdict(dict)
    for r in h.execute("""SELECT g.ocid,g.proveedor_id,SUM(i.monto) m FROM adjudicacion_ganadores g JOIN adjudicacion_items i USING(ocid,adjudicacion_id)
                          WHERE i.situacion='vigente' GROUP BY 1,2"""): monto[r["ocid"]][r["proveedor_id"]] = r["m"] or 0
    reg = collections.defaultdict(dict)
    for r in h.execute("SELECT ocid,proveedor_id,nombre FROM postores WHERE tipo_id='RUC'"): reg[r["ocid"]][r["proveedor_id"]] = r["nombre"]
    h.close()
    for o, d in P.items():
        s = C.segmento_de(d)
        if s not in ("Principal", "Nuevo"): continue
        x = pr.get(d["nomenclatura"]); q, pul, sep, clase, incl, marca = (x[0], x[1], x[2], x[3], x[4], x[5]) if x else (None, None, None, None, None, None)
        if not pul:
            m = re.search(r"\b(65|75|82|85|86|98|100|105|110)\s*(?:\"|''|”|PULG)", d["objeto"] or "", re.I); pul = int(m[1]) if m else None
        out.append({"ocid": o, "id_seace": d["id_seace"], "nomenclatura": d["nomenclatura"], "entidad": d["entidad"], "departamento": d["departamento"], "fecha": d["fecha_convocatoria"], "estado": d["estado"], "monto": d["monto"],
                    "objeto": d["objeto"], "pulgadas": pul, "cantidad": q, "por_pantalla": sep or (d["monto"] / q if q and d["monto"] else None), "clase": clase or NUEVO, "incluye": incl or "Sin revisar el contrato", "marca": marca,
                    "ganadores": [(g[0], g[2]) for g in d["ganadores"]], "montos": monto.get(o, {}), "registrados": reg.get(o, {}), "revisada": s == "Principal", "enlace": d["url_proceso"]})
    return sorted(out, key=lambda r: r["fecha"] or "", reverse=True)


def posicion(M, of=None, ruc=C.BRIGHTER):
    """Lugar de Brighter por monto adjudicado vigente. Las ofertas salen solo de las actas leídas."""
    of = C.ofertas_del_estudio() if of is None else of
    g = collections.Counter(); n = collections.Counter(); nom = {}
    for r in M:
        for a, m in r["montos"].items(): g[a] += m; n[a] += 1
        nom.update(dict(r["ganadores"]))
    tot = sum(r["monto"] for r in M); mio = g.get(ruc, 0)
    return {"compras": len(M), "adjudicadas": sum(r["monto"] > 0 for r in M), "monto_mercado": round(tot, 2), "ganadores": len([x for x in g if g[x] > 0]), "monto": round(mio, 2), "ganadas": n.get(ruc, 0),
            "parte": round(mio / tot, 4) if tot else 0, "puesto": 1 + sum(v > mio for v in g.values()) if mio else None,
            "participo": sum(ruc in r["registrados"] or of.get((r["nomenclatura"], ruc), ("", "", ""))[0] in ("Sí", "En consorcio") for r in M),
            "oferto": sum(of.get((r["nomenclatura"], ruc), ("", "", ""))[0] in ("Sí", "En consorcio") for r in M),
            "primeros": [(nom.get(a, a), round(m, 2), n[a]) for a, m in g.most_common(5)]}


def parecidas(M, pulgadas=None, cuantas=8):
    """Compras adjudicadas del mismo tamaño (±4 pulgadas), las más recientes. Sin tamaño pedido, las más recientes."""
    x = [r for r in M if r["monto"] and r["por_pantalla"] and (pulgadas is None or (r["pulgadas"] and abs(r["pulgadas"] - pulgadas) <= 4))]
    return x[:cuantas]


def rivales(entidad, depto, cuando, top=6, db=None):
    """Quiénes probablemente se REGISTREN, con cuántas veces ofertaron y ganaron de verdad según las actas."""
    import historial, predictor, pandas as pd
    db = db or C.AN; h = historial.Historial(historial.cargar(db))
    if h.n_procesos < 15: return []
    x = predictor.predecir(predictor.entrenar(h), h, pd.Timestamp(cuando), entidad, (depto or "").upper(), [], top=top).to_dict("records")
    c = C.ro(db); R = {r["ruc"]: dict(r) for r in c.execute("SELECT * FROM ranking_empresas")}; c.close()
    return [{"empresa": r["nombre"], "ruc": r["ruc"], "prob_registro": r["prob"], "registros": R.get(r["ruc"], {}).get("participaciones"), "ofertas": R.get(r["ruc"], {}).get("ofertas_conocidas"),
             "con_acta": R.get(r["ruc"], {}).get("procesos_con_acta"), "ganadas": R.get(r["ruc"], {}).get("adjudicadas"), "marca": R.get(r["ruc"], {}).get("marca_pantalla")} for r in x]


def que_mas_ofertan(top=10, db=None):
    c = C.ro(db or C.AN)
    r = [dict(x) for x in c.execute("SELECT empresa,ruc,participaciones,procesos_con_acta,ofertas_conocidas,adjudicadas,marca_pantalla FROM ranking_empresas WHERE ruc<>? AND ofertas_conocidas>0 ORDER BY ofertas_conocidas DESC,adjudicadas DESC,participaciones LIMIT ?", (C.BRIGHTER, top))]
    c.close(); return r


# ------------------------------------------------------------------ qué cambió
def foto(M, abiertas=None, of=None):
    return {"fecha": dt.date.today().isoformat(), "compras": {r["ocid"]: {k: r[k] for k in ("nomenclatura", "entidad", "estado", "monto", "fecha", "enlace")} | {"ganadores": " / ".join(g[1] for g in r["ganadores"])} for r in M},
            "abiertas": None if abiertas is None else {a["id"]: {"nomenclatura": a["nomenclatura"], "entidad": a["entidad"], "sugerencia": a["sugerencia"], "cierre": str(a["cierre"] or "")} for a in abiertas}, "brighter": posicion(M, of)}


def foto_anterior(hoy=None):
    """La última foto de un día anterior. La primera vez se arma con el historial previo a la actualización."""
    hoy = hoy or dt.date.today().isoformat()
    f = sorted(p for p in FOTOS.glob("foto_*.json") if p.stem[5:] < hoy)
    if f: return json.loads(f[-1].read_text(encoding="utf-8"))
    a = C.HIST.with_name("historial.anterior.db")
    if not a.exists(): return None
    x = foto(mercado(a)); c = C.ro(a); x["fecha"] = c.execute("SELECT MAX(substr(fecha_actualizacion,1,10)) FROM universo").fetchone()[0]; c.close(); return x


def cambios(antes, ahora):
    """[(tipo, texto, enlace)]; compara dos fotos."""
    if not antes: return []
    out = []; A, B = antes["compras"], ahora["compras"]
    for k, b in B.items():
        a = A.get(k); q = f"{b['nomenclatura']} · {b['entidad']}"
        if a is None: out.append(("Nueva" if (b["fecha"] or "") >= str(dt.date.fromisoformat(antes["fecha"]) - dt.timedelta(days=45)) else "Recuperada (antes no estaba en la base)", f"{q}. Estado: {b['estado']}" + (f", S/ {b['monto']:,.0f} a {b['ganadores']}" if b["monto"] else ""), b["enlace"]))
        elif a["estado"] != b["estado"]:
            t = b["estado"] if b["estado"] in ("Adjudicado", "Desierto") else "Cambió de estado"
            out.append((t, f"{q}. Antes: {a['estado']}; ahora: {b['estado']}" + (f", S/ {b['monto']:,.0f} a {b['ganadores']}" if b["monto"] else ""), b["enlace"]))
        elif abs((a["monto"] or 0) - (b["monto"] or 0)) > 1: out.append(("Cambió el monto", f"{q}. Antes S/ {a['monto']:,.0f}; ahora S/ {b['monto']:,.0f}", b["enlace"]))
    for k, a in A.items():
        if k not in B: out.append(("Ya no figura", f"{a['nomenclatura']} · {a['entidad']}: dejó de estar en la lista (cambió su código o su clasificación)", a["enlace"]))
    if antes.get("abiertas") is not None and ahora.get("abiertas") is not None:
        X, Y = antes["abiertas"], ahora["abiertas"]
        out += [("Abierta nueva", f"{b['nomenclatura']} · {b['entidad']}: {b['sugerencia']}", None) for k, b in Y.items() if k not in X] + [("Cerró", f"{a['nomenclatura']} · {a['entidad']}", None) for k, a in X.items() if k not in Y]
    return out


if __name__ == "__main__":
    M = mercado(); p = posicion(M); print(p); [print(r["nomenclatura"], r["entidad"][:40], r["fecha"], r["estado"], r["monto"], r["revisada"]) for r in M if not r["revisada"]]
    a = foto_anterior(); [print(c[:2]) for c in cambios(a, foto(M))]
