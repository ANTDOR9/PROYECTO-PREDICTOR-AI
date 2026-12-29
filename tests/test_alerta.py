"""Alerta diaria de punta a punta con modelo simulado y postores sintéticos.
Ejecutar:  python tests/test_alerta.py"""
import sys, tempfile, json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(RAIZ / "src"), str(RAIZ / "src" / "ia"), str(RAIZ / "src" / "ml")]
import cliente, clasificar_llm, sintetico  # noqa: E402
import alerta_diaria as A  # noqa: E402

tmp = Path(tempfile.mkdtemp())
sintetico.generar(tmp / "an.db", procesos_por_anio=30)
A.DB_AN, A.CACHE, A.SALIDA = tmp / "an.db", tmp / "cache.json", tmp / "alertas"

# lista de abiertas de prueba: la real cambia todos los días y hay días sin ninguna del rubro
import sqlite3, vigentes  # noqa: E402
from datetime import datetime, timedelta  # noqa: E402
A.DB = tmp / "lic.db"
A.filtro.LEIDAS = tmp / "no_hay.json"
con = sqlite3.connect(A.DB); vigentes.tabla(con)
f = lambda d: (datetime.now() + timedelta(days=d)).strftime("%d/%m/%Y 23:59:00")  # noqa: E731
for i, (d, it, dias) in enumerate([("ADQUISICION DE PANTALLAS INTERACTIVAS DE 86 PULGADAS", "", 5), ("PANTALLA LED DE GRAN FORMATO", "", 6),
                                   ("EQUIPAMIENTO DE AULA PARA LA EMPRESA", "SILLA | TELEVISOR", 7), ("SOFTWARE SMART DE GESTION", "", 7),
                                   ("PIZARRA INTERACTIVA YA CERRADA", "", -1)]):
    con.execute("INSERT INTO vigentes(id,nomenclatura,entidad,objeto,tipo_proceso,descripcion,valor_referencial,fecha_fin_inscripcion,"
                "fecha_presentacion,texto_items) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (i, f"LP-{i}", "UNIVERSIDAD DE AREQUIPA", "Bien", "LP", d, "---", f(dias), f(dias + 1), it))
con.commit(); con.close()
assert [x["nomenclatura"] for x in A.candidatas(datetime.now().date())] == ["LP-0", "LP-1", "LP-2"]

cliente.estado = lambda cfg=None: {"servidor": True, "modelo": True, "elegido": "falso"}
def falso_json(sistema, usuario, json_modo=False, cfg=None):
    if json_modo:
        panel = "LED" not in usuario            # simula descartar la pantalla LED
        return {"categoria": "INTERACTIVA" if panel else "LED/VIDEOWALL",
                "es_panel_interactivo": panel, "motivo": "simulado"}
    return "Mirar los requisitos de OPS."
clasificar_llm.chat = falso_json
cliente.chat = falso_json

sys.argv = ["alerta_diaria.py"]
assert A.main() == 0
md = next((tmp / "alertas").glob("alerta_*.md")).read_text(encoding="utf-8")
assert "🤖 Mirar los requisitos" in md
assert "Descartadas por la IA" in md and "PANTALLA LED DE GRAN FORMATO" in md
assert "Probables inscritos (registrarse no es ofertar)" in md
assert json.loads((tmp / "cache.json").read_text())      # la clasificación quedó en caché
print("OK: alerta diaria verificada")
