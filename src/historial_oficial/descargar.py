"""Baja los paquetes mensuales OCDS del portal oficial del OECE (reanudable, con manifiesto).

    python src/historial_oficial/descargar.py --anios 2023 2024 2025 2026

Cada zip se compara con el SHA-256 que publica el propio OECE. El cliente se identifica con
un nombre genérico propio: el portal rechaza (403) a curl y a requests sin identificar.
"""
import argparse, concurrent.futures as cf, datetime as dt, hashlib, json, time, zipfile
from pathlib import Path
import requests

SALIDA = Path(__file__).resolve().parents[2] / "data" / "historial_oficial"
CRUDOS = SALIDA / "crudos"
BASE = "https://contratacionesabiertas.oece.gob.pe/api/v1"
CAB = {"User-Agent": "historial-oficial/1.0 (descarga de datos abiertos)"}
PAUSA = 1.0


def pedir(url, **kw):
    for i in range(5):
        try:
            r = requests.get(url, headers={**CAB, **kw.pop("extra", {})}, timeout=90, **kw)
            if r.status_code not in (429, 500, 502, 503, 504):
                r.raise_for_status()
                return r
            error = f"HTTP {r.status_code}"
        except (requests.ConnectionError, requests.Timeout) as e:
            error = repr(e)
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"{url}: {error}")


def listar():
    filas, p, n = [], 1, 1
    while p <= n:
        j = pedir(f"{BASE}/files?page={p}&paginateBy=100&format=json").json()
        filas += j["results"]; n = j["pagination"]["num_pages"]; p += 1
        time.sleep(PAUSA)
    return filas


def sha(ruta):
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def bajar(f):
    url = f["files"]["json"].replace(".osce.", ".oece.")
    destino = CRUDOS / f"{f['id']}.json.zip"
    parcial = destino.with_suffix(".part")
    if not destino.exists():
        for _ in range(6):                      # reanuda con Range si se corta
            hecho = parcial.stat().st_size if parcial.exists() else 0
            try:
                with pedir(url, stream=True, extra={"Range": f"bytes={hecho}-"} if hecho else {}) as r:
                    modo = "ab" if hecho and r.status_code == 206 else "wb"
                    if modo == "wb": hecho = 0
                    total = hecho + int(r.headers["Content-Length"])
                    with open(parcial, modo) as s:
                        for b in r.iter_content(1 << 18): s.write(b)
                if parcial.stat().st_size == total: break
            except (requests.ConnectionError, requests.Timeout,
                    requests.exceptions.ChunkedEncodingError):
                time.sleep(5)
        else:
            raise RuntimeError(f"{f['id']}: descarga incompleta")
        parcial.replace(destino)
    with zipfile.ZipFile(destino) as z:
        malo = z.testzip()
        dentro = {}
        for i in z.infolist():
            h = hashlib.sha256()
            with z.open(i) as s:
                for b in iter(lambda: s.read(1 << 20), b""): h.update(b)
            dentro[i.filename] = {"bytes": i.file_size, "sha256": h.hexdigest()}
    publicado = pedir(f["files"]["sha"].replace(".osce.", ".oece.")).text.strip().split()[0].lower()
    propio = sha(destino)
    coincide = ("zip" if propio == publicado else
                "contenido" if publicado in [d["sha256"] for d in dentro.values()] else "NO")
    time.sleep(PAUSA)
    return {"id": f["id"], "fuente": f["source"], "anio": f["year"], "mes": f["month"], "url": url,
            "publicado": f["timestamp"], "descargado": dt.datetime.fromtimestamp(destino.stat().st_mtime).isoformat(timespec="seconds"),
            "archivo": destino.name, "bytes": destino.stat().st_size, "sha256": propio,
            "sha256_oficial": publicado, "coincide_sello_oficial": coincide,
            "zip_integro": malo is None, "contenido": dentro}


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--anios", nargs="+", default=["2023", "2024", "2025", "2026"])
    a = ap.parse_args(); CRUDOS.mkdir(parents=True, exist_ok=True)
    cat = listar()
    (SALIDA / "catalogo_oficial.json").write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    quiero = [f for f in cat if f["year"] in a.anios]
    print(f"catálogo: {len(cat)} archivos; a bajar: {len(quiero)}", flush=True)
    ok, mal = [], []
    with cf.ThreadPoolExecutor(3) as ex:
        fut = {ex.submit(bajar, f): f["id"] for f in quiero}
        for x in cf.as_completed(fut):
            try:
                m = x.result(); ok.append(m)
                print(m["id"], m["bytes"], "sello:", m["coincide_sello_oficial"], flush=True)
            except Exception as e:                                   # noqa: BLE001
                mal.append({"id": fut[x], "error": repr(e)}); print("FALLO", fut[x], repr(e), flush=True)
    ok.sort(key=lambda m: m["id"])
    (SALIDA / "manifiesto.json").write_text(json.dumps({"archivos": ok, "fallos": mal}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"FIN ok={len(ok)} fallos={len(mal)} sin_sello={sum(m['coincide_sello_oficial']=='NO' for m in ok)}")


if __name__ == "__main__":
    main()
