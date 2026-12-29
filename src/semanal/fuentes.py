"""Actualiza cada fuente SIN arriesgar lo que ya hay.

Regla única: se baja a un sitio temporal, se valida y solo entonces se reemplaza. Si una fuente
falla, se conserva lo anterior y `estado_fuentes.json` guarda la fecha real de los datos que quedan.
"""
from __future__ import annotations

import concurrent.futures as cf, datetime as dt, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for _s in ("", "historial_oficial", "estudio_mercado"):
    _r = str(RAIZ / "src" / _s) if _s else str(RAIZ / "src")
    if _r not in sys.path: sys.path.insert(0, _r)

DB = RAIZ / "data" / "licitaciones.db"
HIST = RAIZ / "data" / "historial_oficial"
ESTADO = HIST / "estado_fuentes.json"
#: Una descarga con menos de esta fracción de lo que había se considera rota, no una novedad.
MINIMO = {"vigentes": .35, "perucompras": .8, "petroperu": .8, "bnacion": .5}
#: Piso absoluto, para la primera vez.
PISO = {"vigentes": 200, "perucompras": 50, "petroperu": 20, "bnacion": 5}


class FuenteError(RuntimeError):
    pass


def leer_estado(ruta=None):
    try: return json.loads((ruta or ESTADO).read_text(encoding="utf-8"))
    except (OSError, ValueError): return {}


def anotar(nombre, ok, detalle, fecha_datos=None, ruta=None):
    """Guarda el resultado. Si falló, la fecha de los datos sigue siendo la de la última vez que salió bien."""
    ruta = ruta or ESTADO
    e = leer_estado(ruta); a = e.get(nombre, {}); ahora = dt.datetime.now().isoformat(timespec="seconds")
    e[nombre] = {"ok": ok, "intento": ahora, "detalle": str(detalle)[:400],
                 "datos_al": (fecha_datos or ahora) if ok else a.get("datos_al"),
                 "bajado": ahora if ok else a.get("bajado")}
    ruta.parent.mkdir(parents=True, exist_ok=True)
    t = ruta.with_suffix(".tmp"); t.write_text(json.dumps(e, ensure_ascii=False, indent=1), encoding="utf-8"); t.replace(ruta)
    return e[nombre]


def reemplazar_tabla(nueva: Path, tabla: str, db: Path = DB):
    """Copia `tabla` de la base temporal a la real en una sola transacción, si pasa la validación."""
    n = sqlite3.connect(nueva)
    try:
        filas = n.execute(f"SELECT * FROM {tabla}").fetchall()
        cols = [r[1] for r in n.execute(f"PRAGMA table_info({tabla})")]
        ddl = n.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone()[0]
    finally: n.close()
    con = sqlite3.connect(db, timeout=30)
    try:
        hay = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tabla,)).fetchone()
        antes = con.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0] if hay else 0
        minimo = max(PISO.get(tabla, 1), int(antes * MINIMO.get(tabla, .8)))
        if len(filas) < minimo:
            raise FuenteError(f"{tabla}: llegaron {len(filas)} filas y se esperaban al menos {minimo}; se conserva lo anterior")
        con.isolation_level = None; con.execute("BEGIN IMMEDIATE")
        try:
            if hay: con.execute(f"DROP TABLE {tabla}")
            con.execute(ddl)
            con.executemany(f"INSERT INTO {tabla}({','.join(cols)}) VALUES({','.join('?' * len(cols))})", filas)
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK"); raise
    finally: con.close()
    return antes, len(filas)


def _con_extractor(modulo: str, tabla: str, db: Path):
    """Corre el extractor del proyecto contra una base temporal; la real no se toca hasta validar."""
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t) / "nueva.db"
        codigo = ("import sys,importlib;sys.path.insert(0,sys.argv[1]);m=importlib.import_module(sys.argv[2]);c=m.cfg();"
                  "c['salida']['base_datos']=sys.argv[3];m.cfg=lambda:c;sys.argv=[sys.argv[2]];m.main()")
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", codigo, str(RAIZ / "src"), modulo, str(tmp)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, cwd=RAIZ)
        if r.returncode: raise FuenteError((r.stderr.strip().splitlines() or ["falló sin mensaje"])[-1])
        if "ERROR" in r.stdout: raise FuenteError(next(l for l in r.stdout.splitlines() if "ERROR" in l).strip())
        return reemplazar_tabla(tmp, tabla, db)


def _max_fecha(tabla, col, formato, db):
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True)
    try: v = [x for x, in con.execute(f"SELECT {col} FROM {tabla}")]
    finally: con.close()
    f = []
    MES = {m: f'{i:02d}' for i, m in enumerate('Ene Feb Mar Abr May Jun Jul Ago Sep Oct Nov Dic'.split(), 1)}; MES['Set'] = '09'
    for x in v:
        x = re.sub('-([A-Z][a-z]{2})-', lambda m: f'-{MES.get(m[1], m[1])}-', str(x))
        try: f.append(dt.datetime.strptime(str(x)[:len(dt.datetime(2026, 1, 1).strftime(formato))], formato).date())
        except ValueError: pass
    f = [x for x in f if x <= dt.date.today()]
    return max(f).isoformat() if f else None


def tabla_simple(nombre, db=DB):
    antes, n = _con_extractor(nombre, nombre, db)
    ult = {"vigentes": ("fecha_convocatoria", "%d/%m/%Y"), "perucompras": ("fecha_aceptacion", "%d/%m/%Y"),
           "bnacion": ("fecha", "%d-%m-%Y"), "petroperu": ("fecha", "%d-%m-%Y")}.get(nombre)
    ult = _max_fecha(nombre, *ult, db) if ult else None
    return f"{n} registros (antes {antes})" + (f"; el más reciente es del {ult}" if ult else ""), ult


# --------------------------------------------------------------- paquetes OECE
def _bajar_paquete(f, sello, D):
    """Descarga, comprueba el sello oficial y reemplaza. El zip anterior se guarda una generación."""
    destino = D.CRUDOS / f"{f['id']}.json.zip"; nuevo = destino.with_suffix(".nuevo")
    for intento in range(3):
        with D.pedir(f["files"]["json"].replace(".osce.", ".oece."), stream=True) as r, open(nuevo, "wb") as s:
            for b in r.iter_content(1 << 18): s.write(b)
        try:
            with zipfile.ZipFile(nuevo) as z:
                if z.testzip(): raise zipfile.BadZipFile("contenido dañado")
                import hashlib
                dentro = {}
                for i in z.infolist():
                    h = hashlib.sha256()
                    with z.open(i) as g:
                        for b in iter(lambda: g.read(1 << 20), b""): h.update(b)
                    dentro[i.filename] = {"bytes": i.file_size, "sha256": h.hexdigest()}
            propio = D.sha(nuevo)
            if sello == propio or sello in [x["sha256"] for x in dentro.values()]: break
            error = "no coincide con el sello oficial"
        except zipfile.BadZipFile as e: error = str(e)
        sello = D.pedir(f["files"]["sha"].replace(".osce.", ".oece.")).text.split()[0].lower()   # pudo cambiar a mitad
    else:
        nuevo.unlink(missing_ok=True); raise FuenteError(f"{f['id']}: {error}")
    if destino.exists():
        ant = HIST / "crudos_anteriores"; ant.mkdir(exist_ok=True); os.replace(destino, ant / destino.name)
    os.replace(nuevo, destino)
    return {"id": f["id"], "fuente": f["source"], "anio": f["year"], "mes": f["month"], "url": f["files"]["json"].replace(".osce.", ".oece."),
            "publicado": f["timestamp"], "descargado": dt.datetime.now().isoformat(timespec="seconds"), "archivo": destino.name,
            "bytes": destino.stat().st_size, "sha256": propio, "sha256_oficial": sello,
            "coincide_sello_oficial": "zip" if propio == sello else "contenido", "zip_integro": True, "contenido": dentro}


def oece(desde=2023):
    """Baja solo los paquetes cuyo sello cambió y reconstruye el historial."""
    import descargar as D
    ruta = HIST / "manifiesto.json"; D.CRUDOS.mkdir(parents=True, exist_ok=True)
    man = {a["id"]: a for a in json.loads(ruta.read_text(encoding="utf-8"))["archivos"]} if ruta.exists() else {}
    cat = [f for f in D.listar() if f["year"].isdigit() and int(f["year"]) >= desde and f["source"] == "seace_v3"]
    if len(cat) < len(man): raise FuenteError(f"el catálogo oficial trae {len(cat)} paquetes y ya había {len(man)}")
    sello = lambda f: (f, D.pedir(f["files"]["sha"].replace(".osce.", ".oece.")).text.split()[0].lower())
    with cf.ThreadPoolExecutor(3) as ex: sellos = list(ex.map(sello, cat))
    faltan = [(f, s) for f, s in sellos if man.get(f["id"], {}).get("sha256_oficial") != s or not (D.CRUDOS / f"{f['id']}.json.zip").exists()]
    mal = []
    with cf.ThreadPoolExecutor(3) as ex:
        fut = {ex.submit(_bajar_paquete, f, s, D): f["id"] for f, s in faltan}
        for x in cf.as_completed(fut):
            try:
                m = x.result(); man[m["id"]] = m; print(" ", m["id"], f"{m['bytes'] / 1e6:.1f} MB, sello correcto", flush=True)
            except Exception as e:                                   # noqa: BLE001
                mal.append({"id": fut[x], "error": repr(e)}); print("  FALLÓ", fut[x], repr(e), flush=True)
    t = ruta.with_suffix(".tmp")
    t.write_text(json.dumps({"archivos": sorted(man.values(), key=lambda m: m["id"]), "fallos": mal}, ensure_ascii=False, indent=1), encoding="utf-8"); t.replace(ruta)
    # también si la vez anterior se bajó todo pero no se llegó a reconstruir
    hdb = HIST / "historial.db"
    if not hdb.exists() or any(z.stat().st_mtime > hdb.stat().st_mtime for z in D.CRUDOS.glob("*.zip")): reconstruir()
    con = sqlite3.connect(f"file:{(HIST / 'historial.db').as_posix()}?mode=ro", uri=True)
    fin = con.execute("SELECT MAX(substr(fecha_actualizacion,1,10)) FROM universo").fetchone()[0]; con.close()
    if mal: raise FuenteError(f"{len(mal)} de {len(faltan)} paquetes no se pudieron renovar ({', '.join(m['id'][-7:] for m in mal[:6])}); de esos queda la versión anterior")
    return f"{len(faltan)} paquetes renovados de {len(cat)}; el último cambio registrado es del {fin}", fin


def reconstruir():
    """historial.db nuevo en un archivo aparte; entra solo si no perdió datos."""
    db = HIST / "historial.db"; prueba = HIST / "historial.prueba.db"; prueba.unlink(missing_ok=True)
    r = subprocess.run([sys.executable, "-X", "utf8", str(RAIZ / "src" / "historial_oficial" / "construir.py"), "--salida", str(prueba)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1800)
    if r.returncode: raise FuenteError("no se pudo reconstruir el historial: " + (r.stderr.strip().splitlines() or ["?"])[-1])
    def cuenta(p):
        c = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
        try: return [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("universo", "procesos", "postores", "adjudicado_vigente")]
        finally: c.close()
    n = cuenta(prueba)
    if db.exists():
        a = cuenta(db)
        if any(x < y * .97 for x, y in zip(n, a)): raise FuenteError(f"el historial nuevo tiene menos datos ({n}) que el anterior ({a}); se conserva el anterior")
        shutil.copy2(db, HIST / "historial.anterior.db")
    for i in range(6):
        try: os.replace(prueba, db); return n
        except PermissionError: time.sleep(5)
    raise FuenteError("historial.db está abierto en otro programa; ciérrelo y vuelva a correr")


NOMBRES = {"vigentes": "SEACE, licitaciones abiertas", "oece": "OECE, historial oficial", "perucompras": "Perú Compras",
           "petroperu": "PetroPerú", "bnacion": "Banco de la Nación"}


def actualizar(cuales=None, db=DB, estado=None):
    """Corre todas las fuentes. Una que falla no detiene a las demás."""
    res = {}
    def una(n):
        try:
            det, fecha = oece() if n == "oece" else tabla_simple(n, db); return n, True, det, fecha
        except Exception as e:                                       # noqa: BLE001
            return n, False, f"{type(e).__name__}: {e}" if not isinstance(e, FuenteError) else str(e), None
    with cf.ThreadPoolExecutor(3) as ex:
        for f in cf.as_completed([ex.submit(una, n) for n in (cuales or NOMBRES)]):
            n, ok, det, fecha = f.result(); res[n] = anotar(n, ok, det, fecha, estado)
            print(("OK    " if ok else "FALLÓ ") + NOMBRES[n] + ": " + det, flush=True)
    return res


if __name__ == "__main__":
    actualizar(sys.argv[1:] or None)
