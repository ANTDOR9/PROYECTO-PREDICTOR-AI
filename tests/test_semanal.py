"""Resumen semanal: filtro, fuentes caídas, lectura, reglas, cambios y archivos.  python tests/test_semanal.py
No usa internet ni toca las bases reales."""
import datetime as dt, json, sqlite3, sys, tempfile, zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "src"), str(RAIZ / "src" / "semanal"), str(RAIZ / "src" / "ml")]
if hasattr(sys.stdout, "reconfigure"): sys.stdout.reconfigure(errors="replace")
import abiertas as A, conectar as C, filtro, fuentes as F, informe_semanal as I, resumen as R, vigentes as V  # noqa: E402

tmp = Path(tempfile.mkdtemp())

# ---- filtro: términos cortos y exclusiones por palabra completa
assert filtro.coincide("smart tv de 65", ["smart tv"]) and not filtro.coincide("software smart de gestion", ["smart tv"])
assert not filtro.coincide("pantalla para lampara", ["pantalla led"]) and filtro.coincide("pantallas led exterior", ["pantalla led"])
assert filtro.coincide("pantalla interactiva para la empresa", ["pantalla interactiva"], ["presa"])
assert not filtro.coincide("pantalla interactiva para la presa", ["pantalla interactiva"], ["presa"])
assert not filtro.en_alguno(["pantalla para lampara", "luz led"], ["pantalla led"])      # no junta dos ítems distintos

# ---- una fuente caída: conserva lo anterior, guarda su fecha y no detiene a las demás
db, est = tmp / "lic.db", tmp / "estado.json"
con = sqlite3.connect(db); con.execute("CREATE TABLE perucompras(nro TEXT, fecha_aceptacion TEXT)")
con.executemany("INSERT INTO perucompras VALUES(?,?)", [(str(i), "20/12/2026 00:00:00") for i in range(100)]); V.tabla(con); con.commit(); con.close()
est.write_text(json.dumps({"perucompras": {"ok": True, "intento": "2026-12-20T08:00:00", "detalle": "100", "datos_al": "2026-12-20", "bajado": "2026-12-20T08:00:00"}}), encoding="utf-8")


def falso(modulo, tabla, base):
    if tabla == "perucompras": raise F.FuenteError("la web no responde")
    n = tmp / f"{tabla}.db"; c = sqlite3.connect(n); V.tabla(c)
    c.executemany("INSERT INTO vigentes(id,nomenclatura,fecha_convocatoria) VALUES(?,?,?)", [(i, f"LP-{i}", "28/12/2026 10:00:00") for i in range(300)]); c.commit(); c.close()
    return F.reemplazar_tabla(n, tabla, base)


real, F._con_extractor = F._con_extractor, falso
r = F.actualizar(["vigentes", "perucompras"], db, est); F._con_extractor = real
assert r["vigentes"]["ok"] and not r["perucompras"]["ok"] and "no responde" in r["perucompras"]["detalle"]
assert r["perucompras"]["bajado"].startswith("2026-12-20") and r["perucompras"]["datos_al"].startswith("2026-12-20")
con = sqlite3.connect(db); assert [con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("perucompras", "vigentes")] == [100, 300]; con.close()
n = tmp / "poca.db"; c = sqlite3.connect(n); c.execute("CREATE TABLE perucompras(nro TEXT, fecha_aceptacion TEXT)"); c.execute("INSERT INTO perucompras VALUES('1','x')"); c.commit(); c.close()
try: F.reemplazar_tabla(n, "perucompras", db); raise SystemExit("debió rechazar una descarga incompleta")
except F.FuenteError: pass

# ---- lectura de Word y del requerimiento
import texto_office                                                  # noqa: E402
w = tmp / "bases.docx"
with zipfile.ZipFile(w, "w") as z:
    z.writestr("[Content_Types].xml", "<Types/>"); z.writestr("word/document.xml", '<w:document xmlns:w="x"><w:body><w:p><w:r><w:t>2 pantallas interactivas de 86"</w:t></w:r></w:p></w:body></w:document>')
assert "pantallas interactivas" in texto_office.texto(w, "docx")
T = ('ESPECIFICACIONES TÉCNICAS\n5 Pantalla interactiva 86"\n1 Pantalla interactiva 65"\n',
     'PANTALLA CANTIDAD: 5\nINTERACTIVA 86"\n- Resolución: 4K UHD (3840 x 2160)\n- Brillo: entre 350 y 450 cd/m2\n- 20 a 40 puntos táctiles\n- Memoria: 4 GB RAM y 32 GB de almacenamiento interno\n- Vida útil del panel: mínimo 50,000 horas\n'
     'PANTALLA CANTIDAD: 1\nINTERACTIVA 65"\n- Tamaño de pantalla: 65 pulgadas\n- Resolución: 4K UHD\n- Brillo: mínimo 900 cd/m2\n- 20 puntos de toque\n- Memoria: 8 GB RAM\n')
pag = lambda o: [("bases.pdf", i + 1, t, o) for i, t in enumerate(T)]  # noqa: E731
i, _ = A.buscar_pantallas(pag("texto")); assert i == [0, 1]
assert [q[:2] for q in A.cuadro(pag("texto"))] == [(5, 86), (1, 65)]
assert A.cuadro([("x", 36, 'PANTALLA DIGITAL INTERACTNA 86" - 4K\nUnidad de medida: Unidad (UND)\nCantidad: 23', "ocr")])[0][:2] == (23, 86)
e86, e65 = A.exigencias(pag("texto"), i, 86), A.exigencias(pag("texto"), i, 65)
assert e86["brillo_cdm2"]["valor"] == 350 and e65["brillo_cdm2"]["valor"] == 900 and e86["ram_gb"]["valor"] == 4 and e65["ram_gb"]["valor"] == 8
assert e86["puntos_tactiles"]["valor"] == 20 and e86["vida_util_horas"]["valor"] == 50000 and e86["brillo_cdm2"]["pagina"] == 2 and "350" in e86["brillo_cdm2"]["cita"]
assert not A.buscar_pantallas([("c", 1, "Cámara con pantalla táctil abatible de 3 pulgadas", "texto")])[0]
res = {x["exigencia"]: x["resultado"] for x in A.comparar(e65 | {"tamano_pulgadas": {"valor": 65, "pagina": 1, "origen": "texto", "documento": "", "cita": ""}})[1]}
assert res["Brillo"] == A.NO and res["Memoria RAM"] == A.SI
ocr = A.comparar({k: {**v, "origen": "ocr"} for k, v in e65.items()} | {"tamano_pulgadas": {"valor": 65, "pagina": 1, "origen": "ocr", "documento": "", "cita": ""}})[1]
assert ocr and all(x["resultado"] == A.PC for x in ocr)              # lo leído por OCR nunca se da por confirmado

# ---- disponibilidad declarada por Brighter: ni cumple ni incumple; una posibilidad futura no cuenta
import fichas                                                        # noqa: E402
assert {f.sistema_operativo for f in fichas.TODAS if f.marca == "BTOUCH"} == {"Android 15"}     # la ficha no se toca
A.DECLARADO, A.A_MANO = tmp / "declarado.json", tmp / "mano.json"
req = lambda v, o="texto": {k: {"valor": x, "pagina": 1, "origen": o, "documento": "", "cita": ""} for k, x in (("tamano_pulgadas", 86), ("sistema_operativo", v), ("brillo_cdm2", 450))}  # noqa: E731
fila = lambda v, e, o="texto": next(x for x in A.comparar(req(v, o))[1] if x["exigencia"] == e)  # noqa: E731
assert fila("Android 16", "Sistema operativo")["resultado"] == A.NO  # sin la nota, manda la ficha
A.DECLARADO.write_text(json.dumps({"disponible": [{"campo": "sistema_operativo", "valor": "Android 16", "fecha": "29/12/2026"}], "solo_posibilidad": [{"campo": "sistema_operativo", "valor": "Android 17"}]}), encoding="utf-8")
for o in ("texto", "ocr", "mano"):
    q = fila("Android 16", "Sistema operativo", o); assert q["resultado"] == A.PC and q["falta_ficha"] and "Falta ficha del fabricante" in q["nota"] and "Android 15" in q["btouch"], (o, q)
assert fila("Android 17", "Sistema operativo")["resultado"] == A.NO and fila("Android 15", "Sistema operativo")["resultado"] == A.SI and fila("Android 16", "Brillo")["resultado"] == A.NO
assert "no cumple" in fila("Android 16", "Brillo", "ocr")["nota"]
A.A_MANO.write_text(json.dumps([{"nomenclatura": "LP-7", "pulgadas": 86, "sha256": "abc", "campo": "sistema_operativo", "valor": "Android 16", "pagina": 37, "cita": "Android 16 (EDLA) o superior"}]), encoding="utf-8")
m, v = A.a_mano({"sha256": "abc"}, "LP-7", 86); assert m["sistema_operativo"]["origen"] == "mano" and v == 0
assert A.a_mano({"sha256": "otro"}, "LP-7", 86) == ({}, 1) and A.a_mano({"sha256": "abc"}, "LP-8", 86) == ({}, 0)   # si cambian las bases, no se arrastra

# ---- reglas fijas
ya = dt.datetime(2026, 12, 29, 9); D_ = lambda n: ya + dt.timedelta(days=n)  # noqa: E731
base = dict(cierre=D_(10), ofertas=D_(11), bases_ok=True, pide_interactiva=True, otros=[], ilegibles=0, mencion=None, btouch=[{"resultado": A.SI, "origen": "texto"}], fin_consultas=D_(-1), pulgadas=86, medido=.9)
for cambio, regla in (({"cierre": D_(-1)}, "1"), ({"bases_ok": False}, "2"), ({"pide_interactiva": False}, "3"), ({"pide_interactiva": False, "ilegibles": 2}, "2"), ({"pide_interactiva": False, "otros": [("televisor", 1, "texto")]}, "4"),
                      ({"pide_interactiva": False, "mencion": {"pagina": 3}}, "5"), ({"btouch": [{"resultado": A.NO, "origen": "texto"}], "fin_consultas": D_(2)}, "6"), ({"btouch": [{"resultado": A.NO, "origen": "texto"}]}, "7"),
                      ({"btouch": [{"resultado": A.PC, "origen": "ocr"}]}, "8"), ({"medido": .3}, "8"), ({"btouch": [{"resultado": A.PC, "origen": "texto", "falta_ficha": True}]}, "8"), ({"ofertas": D_(3)}, "9"), ({}, "10")):
    assert A.sugerir({**base, **cambio}, ya) == regla, (cambio, regla)

# ---- estados, cambios y archivos (también cuando no hay nada abierto)
assert C.estado("DESIERTO", 0) == "Desierto" and C.estado("CONVOCADO; DESIERTO", 0) == "En curso" and C.estado("CONSENTIDO", 5) == "Adjudicado"
x = lambda e, m, f="2026-12-01": {"nomenclatura": "LP-1", "entidad": "UNI", "estado": e, "monto": m, "fecha": f, "enlace": "", "ganadores": "ACME"}  # noqa: E731
c = R.cambios({"fecha": "2026-12-22", "abiertas": None, "compras": {"a": x("En curso", 0), "b": x("En curso", 0)}}, {"abiertas": {}, "compras": {"a": x("Adjudicado", 9), "b": x("Desierto", 0), "c": x("En curso", 0), "d": x("Adjudicado", 1, "2024-01-01")}})
assert [q[0] for q in c] == ["Adjudicado", "Desierto", "Nueva", "Recuperada (antes no estaba en la base)"] and R.cambios(None, {}) == []
M = [{"ocid": "o", "nomenclatura": "LP-1", "entidad": "UNI", "departamento": "PUNO", "fecha": "2026-01-02", "estado": "Adjudicado", "monto": 100.0, "pulgadas": 86, "cantidad": 2, "por_pantalla": 50.0, "clase": "Solo pantalla", "incluye": "Cables", "marca": None,
      "ganadores": [(C.BRIGHTER, "BRIGHTER")], "montos": {C.BRIGHTER: 100.0}, "registrados": {}, "revisada": True, "enlace": ""}]
p = R.posicion(M, {}); assert p["puesto"] == 1 and p["parte"] == 1 and p["oferto"] == 0
ab = {"id": "7", "nomenclatura": "LP-7", "entidad": "UNIVERSIDAD X", "objeto": "EQUIPOS", "enlace": "https://x.pe", "lugar": "Puno", "cierre": D_(3), "ofertas": D_(4), "fin_consultas": D_(1), "sugerencia": A.REVISAR, "regla": "8", "motivo": A.MOTIVO["8"], "pide_interactiva": True,
      "pantallas": [(5, 86, 1, "ocr")], "pulgadas": 86, "cantidad": 5, "modelo": "BTOUCH", "btouch": [{**q, "modelo": "BTOUCH", "pulgadas": 65} for q in ocr], "avisos": ["Aviso"], "bases": "Bases", "paginas": 2, "por_ocr": 2, "otros": [], "mencion": None, "contraste": "Coincide con la ficha"}
D = {"ahora": ya, "hoy": ya.date(), "abiertas": [ab], "posibles": [], "total_abiertas": 300, "antes": None, "cambios": [], "posicion": p, "foto": {}, "parecidas": {"7": M}, "rivales": {"7": []}, "ofertan": [], "referencia": M, "referencia_toda": M,
     "fuentes": [("SEACE", {"ok": True, "bajado": "2026-12-29T08:00:00", "datos_al": "2026-12-28", "detalle": ""}), ("Perú Compras", r["perucompras"])], "lista": {"clasica_sin_ops": {"86": 98765}, "hub_sin_ops": {}}}
from docx import Document                                            # noqa: E402
from openpyxl import load_workbook                                   # noqa: E402
for k, abi in (("con", [ab]), ("sin", [])):
    d = {**D, "abiertas": abi}; I.word(d, tmp / f"{k}.docx"); I.excel(d, tmp / f"{k}.xlsx")
    doc = Document(tmp / f"{k}.docx"); txt = "\n".join([q.text for q in doc.paragraphs] + [q.text for t in doc.tables for w_ in t.rows for q in w_.cells])
    assert ("no hay ninguna licitación abierta" in txt) == (k == "sin") and "no se pudo actualizar Perú Compras" in txt and "20/12/2026" in txt
    wb = load_workbook(tmp / f"{k}.xlsx"); con_precio = [w_.title for w_ in wb for f in w_.iter_rows(values_only=True) if 98765 in f]
    assert con_precio == ["USO INTERNO"] and "98,765" not in txt     # los precios propios solo salen en su hoja
# ---- no se pisa un archivo que alguien cambió
import importlib.util as iu                                          # noqa: E402
sp = iu.spec_from_file_location("orquestador", RAIZ / "src/semanal/semanal.py"); S = iu.module_from_spec(sp); sp.loader.exec_module(S)
S.ESCRITOS, R.FOTOS, filtro.LEIDAS = tmp / "escritos.json", tmp / "fotos", tmp / "leidas.json"
a1 = S.escribir(D, tmp / "sal"); assert S.escribir(D, tmp / "sal") == a1
a1[0].write_bytes(b"cambiado por Gato"); a2 = S.escribir(D, tmp / "sal")
assert a2[0] != a1[0] and a1[0].read_bytes() == b"cambiado por Gato" and a2[1] == a1[1]
print("OK: resumen semanal verificado")
