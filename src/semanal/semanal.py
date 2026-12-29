"""Actualización y resumen semanal, todo en un paso:  iniciar.bat semanal

  1. baja las fuentes (cada una se valida antes de reemplazar; si falla, queda la anterior)
  2. conecta el historial oficial con el tablero, el predictor, la alerta y el asistente
  3. lee las bases de lo abierto y aplica las reglas fijas
  4. escribe el Word y el Excel en Descargas\\PREDICTOR AI - resumen semanal

  python src/semanal/semanal.py [--sin-descargar] [--salida CARPETA]
"""
from __future__ import annotations

import argparse, datetime as dt, hashlib, json, logging, os, sqlite3, sys, traceback
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for _r in ("src/ml", "src/semanal", "src"):
    if str(RAIZ / _r) not in sys.path: sys.path.insert(0, str(RAIZ / _r))
import abiertas as A, conectar as C, filtro, fuentes as F, informe_semanal as I, resumen as R   # noqa: E402

SALIDA = Path.home() / "Downloads" / "PREDICTOR AI - resumen semanal"
REGISTRO = RAIZ / "data/historial_oficial/semanal/registro.log"
LISTA = RAIZ / "data/fuentes/lista_btouch_gobierno.json"
ESCRITOS = RAIZ / "data/historial_oficial/semanal/escritos.json"   # huella de cada archivo tal como salió de aquí
YARABAMBA = "2024-421-83"


def reunir(ahora=None):
    """Todos los datos del resumen, sin descargar las fuentes grandes."""
    ahora = ahora or dt.datetime.now(); A.limpiar_docs(); abiertas, posibles, sobran = A.analizar_todas(ahora=ahora)
    of = C.ofertas_del_estudio(); M = R.mercado(); hoy = R.foto(M, abiertas, of); antes = R.foto_anterior(ahora.date().isoformat())
    ped = [a for a in abiertas if a["pide_interactiva"]]; riv, par = {}, {}
    for a in ped:
        vis = {}
        for _, z, *_ in a["pantallas"]: vis.update({r["ocid"]: r for r in R.parecidas(M, z, 5)})
        par[a["id"]] = sorted(vis.values(), key=lambda r: r["fecha"] or "", reverse=True)[:8]
        try: riv[a["id"]] = R.rivales(a["entidad"], a["lugar"], a["ofertas"] or ahora)
        except Exception as e: logging.exception("rivales"); a["avisos"].append(f"No se pudieron estimar rivales ({type(e).__name__}).")   # noqa: BLE001
    con = sqlite3.connect(f"file:{A.DB.as_posix()}?mode=ro", uri=True); total = con.execute("SELECT COUNT(*) FROM vigentes").fetchone()[0]; con.close()
    est = F.leer_estado(); toda = R.parecidas(M, None, 999)
    if sobran: logging.warning("%s procesos del rubro quedaron sin abrir por el tope", sobran)
    return {"ahora": ahora, "hoy": ahora.date(), "abiertas": abiertas, "posibles": posibles, "total_abiertas": total, "antes": antes, "cambios": R.cambios(antes, hoy), "posicion": hoy["brighter"], "foto": hoy, "parecidas": par,
            "rivales": riv, "ofertan": R.que_mas_ofertan(), "referencia": toda[:25], "referencia_toda": toda, "fuentes": [(n, est.get(k, {"ok": False, "detalle": "nunca se bajó"})) for k, n in F.NOMBRES.items()],
            "lista": json.loads(LISTA.read_text(encoding="utf-8")) if LISTA.exists() else None, "yarabamba": any(r["ocid"].endswith(YARABAMBA) and r["monto"] for r in M)}


def escribir(D, carpeta):
    """Word y Excel con la fecha en el nombre. Si el de hoy está abierto o alguien lo cambió, no se toca: se guarda otro con la hora."""
    carpeta = Path(carpeta); carpeta.mkdir(parents=True, exist_ok=True); out = []; sello = lambda r: hashlib.sha256(r.read_bytes()).hexdigest()
    hechos = json.loads(ESCRITOS.read_text(encoding="utf-8")) if ESCRITOS.exists() else {}
    for hacer, ext in ((I.word, "docx"), (I.excel, "xlsx")):
        base = f"Resumen semanal {D['hoy']:%Y-%m-%d}"; ruta = carpeta / f"{base}.{ext}"; tmp = carpeta / f"~{base}.tmp.{ext}"; hacer(D, tmp)
        try:
            if ruta.exists() and hechos.get(str(ruta)) != sello(ruta): raise PermissionError("cambiado a mano")
            os.replace(tmp, ruta)
        except PermissionError: ruta = carpeta / f"{base} {dt.datetime.now():%H-%M}.{ext}"; os.replace(tmp, ruta)
        out.append(ruta); hechos[str(ruta)] = sello(ruta)
    ESCRITOS.parent.mkdir(parents=True, exist_ok=True); ESCRITOS.write_text(json.dumps(hechos, ensure_ascii=False, indent=1), encoding="utf-8")
    R.FOTOS.mkdir(parents=True, exist_ok=True); (R.FOTOS / f"foto_{D['hoy']:%Y-%m-%d}.json").write_text(json.dumps(D["foto"], ensure_ascii=False, indent=1), encoding="utf-8")
    filtro.LEIDAS.write_text(json.dumps({"fecha": str(D["hoy"]), "abiertas": [{"id": a["id"], "nomenclatura": a["nomenclatura"], "entidad": a["entidad"], "pide": I.pide(a), "sugerencia": a["sugerencia"], "cierre": str(a["cierre"] or ""), "enlace": a["enlace"]}
                                         for a in D["abiertas"] if a["pide_interactiva"]]}, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sin-descargar", action="store_true", help="usa lo que ya está bajado"); ap.add_argument("--salida", default=str(SALIDA)); a = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(errors="replace")
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=REGISTRO, level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8"); logging.info("inicio")
    try:
        if not a.sin_descargar:
            print("1/4 Bajando las fuentes…", flush=True)
            for n, e in F.actualizar().items(): (logging.info if e.get("ok") else logging.error)("%s: %s", n, e.get("detalle"))
        print("2/4 Conectando el historial oficial…", flush=True); logging.info("conectado %s", C.conectar())
        print("3/4 Leyendo las bases de lo abierto…", flush=True); D = reunir()
        print("4/4 Escribiendo Word y Excel…", flush=True); r = escribir(D, a.salida)
        for t in I.pocas_palabras(D): print(" -", t)
        for x in r: print("Listo:", x); logging.info("escrito %s", x)
        return 0
    except Exception as e:                                           # noqa: BLE001
        logging.error("falló\n%s", traceback.format_exc()); print(f"No se pudo terminar: {type(e).__name__}: {e}\nDetalle en {REGISTRO}"); return 1


if __name__ == "__main__":
    raise SystemExit(main())
