"""Contrasta una muestra aleatoria (semilla fija) con las fichas públicas de SEACE.

La ficha no publica el ganador ni la moneda: esos campos NO se verifican aquí.
El monto adjudicado por ítem viene en `cantidadAdjudicada` (rotulado así por el SEACE).

Tras un ensayo con 30 fichas se fijaron tres reglas:
- (muestra de ensayo 20261223, muestra de validación 20261224)
- la fecha de convocatoria se compara con la etapa «Convocatoria» del cronograma; `fechaPublicacion`
  se informa aparte porque a veces es la de una republicación;
- si el SEACE deja vacío el monto, el campo es «no comparable», no una diferencia;
- si el número del ocid abre OTRO proceso, se cuenta aparte y no se compara ningún otro campo.
"""
import collections as C, csv, json, random, sqlite3, sys, time
import construir as K
import ficha_seace as F

SEMILLA, POR_ANIO = int(sys.argv[1]) if len(sys.argv) > 1 else 20261224, 10
S = K.SALIDA


def num(x):
    try: return float(str(x).replace(",", ""))
    except ValueError: return None


def main():
    con = sqlite3.connect(f"file:{K.DB}?mode=ro", uri=True); con.row_factory = sqlite3.Row
    rnd = random.Random(SEMILLA); muestra = []
    # la muestra 20261223 sirvió para corregir el constructor; la de validación no la repite
    ensayo = S / "contraste_seace_20261223.csv"
    usados = {f["ocid"] for f in csv.DictReader(open(ensayo, encoding="utf-8-sig"))} if ensayo.exists() and SEMILLA != 20261223 else set()
    for a in ("2023", "2024", "2025", "2026"):
        ids = [r[0] for r in con.execute("SELECT ocid FROM procesos WHERE id_seace IS NOT NULL AND substr(periodo_paquete,1,4)=? ORDER BY ocid", (a,)) if r[0] not in usados]
        muestra += [(a, o) for o in rnd.sample(ids, min(POR_ANIO, len(ids)))]
    n = K.E.normaliza; lim = lambda s: "".join(ch for ch in n(s) if ch.isalnum())
    filas = []
    for a, o in muestra:
        p = con.execute("SELECT * FROM procesos WHERE ocid=?", (o,)).fetchone()
        f = {"anio": a, "ocid": o, "nomenclatura": p["nomenclatura"], "respondio": "si", "c_nomenclatura": "", "c_entidad": "", "c_objeto": "", "c_fecha_convocatoria": "", "c_fecha_publicacion": "",
             "c_n_items": "", "c_monto_adjudicado": "", "detalle": ""}
        try:
            x = F.obtener_ficha(p["id_seace"], cache_dir=S / "fichas_seace"); time.sleep(1)
            if not x.get("nomenclatura"): raise F.FichaError("ficha vacía")
        except F.FichaError as e:
            f.update(respondio="no", detalle=str(e)[:200]); filas.append(f); continue
        ig = lambda u, v: "coincide" if u == v else "difiere"; det = []
        f["c_nomenclatura"] = ig(lim(x["nomenclatura"]), lim(p["nomenclatura"]))
        if f["c_nomenclatura"] == "difiere":
            f.update(respondio="otro proceso", c_nomenclatura="", detalle=f"SEACE devolvió {x['nomenclatura']!r}"); filas.append(f); continue
        f["c_entidad"] = ig(lim((x.get("entidadConvocante") or {}).get("nombreOrganismo")), lim(p["entidad"]))
        f["c_objeto"] = ig(lim(x.get("descripcionObjeto")), lim(p["objeto"]))
        d, m, y = (x.get("fechaPublicacion") or "//").split(" ")[0].split("/"); fp = f"{y}-{m}-{d}"
        f["c_fecha_publicacion"] = ig(fp, p["fecha_publicacion"]) if y else "no comparable"
        ini = next((e.get("fechaInicio") for e in x.get("listaCronograma") or [] if (e.get("descripcionEtapa") or e.get("nombreEtapa") or "").strip().upper() == "CONVOCATORIA" and e.get("fechaInicio")), None)
        fc = "-".join(reversed(ini.split("/"))) if ini else None
        f["c_fecha_convocatoria"] = ig(fc, p["fecha_convocatoria"]) if fc else "no comparable"
        its = x.get("listaItems") or []; f["c_n_items"] = ig(len(its), p["n_items"])
        ms = [num(i.get("cantidadAdjudicada")) for i in its]; seace = sum(v for v in ms if v)
        # solo por ítem adjudicado: una fila por ítem y adjudicación
        of = con.execute("SELECT SUM(monto) FROM adjudicacion_items WHERE ocid=? AND situacion NOT IN ('repetida_por_la_fuente','reemplazada')", (o,)).fetchone()[0]
        f["c_monto_adjudicado"] = ("no comparable" if not any(v is not None for v in ms) or (not seace and not of) else "difiere" if not seace or not of else "coincide" if abs(seace - of) < 0.02 else "difiere")
        for k, u, v in (("nomenclatura", x["nomenclatura"], p["nomenclatura"]), ("entidad", (x.get("entidadConvocante") or {}).get("nombreOrganismo"), p["entidad"]),
                        ("objeto", x.get("descripcionObjeto"), p["objeto"]), ("fecha_convocatoria", fc, p["fecha_convocatoria"]), ("fecha_publicacion", fp, p["fecha_publicacion"]), ("n_items", len(its), p["n_items"]), ("monto_adjudicado", seace, of)):
            if f["c_" + k] == "difiere": det.append(f"{k}: SEACE={str(u)[:90]!r} historial={str(v)[:90]!r}")
        f["detalle"] = " | ".join(det); filas.append(f)
    with open(S / f"contraste_seace_{SEMILLA}.csv", "w", newline="", encoding="utf-8-sig") as h:
        w = csv.DictWriter(h, fieldnames=list(filas[0])); w.writeheader(); w.writerows(filas)
    res = {"semilla": SEMILLA, "muestra": len(filas), "respuesta": dict(C.Counter(f["respondio"] for f in filas)), "por_anio": dict(C.Counter(f["anio"] for f in filas)),
           "campos": {k[2:]: dict(C.Counter(f[k] for f in filas if f[k])) for k in filas[0] if k.startswith("c_")}}
    (S / f"contraste_seace_{SEMILLA}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))
    for f in filas:
        if f["detalle"]: print(f["ocid"], f["detalle"])


if __name__ == "__main__":
    main()
