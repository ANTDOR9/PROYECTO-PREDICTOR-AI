"""Escribe data/historial_oficial/INFORME.md con cifras leídas de historial.db y de los JSON de control."""
import csv, json, sqlite3
import construir as K

S = K.SALIDA


def main():
    c = sqlite3.connect(f"file:{K.DB}?mode=ro", uri=True)
    q = lambda s, *a: c.execute(s, a).fetchall()
    u = lambda s, *a: (lambda r: r[0] if len(r) == 1 else r)(c.execute(s, a).fetchone())
    J = lambda n: json.loads((S / n).read_text(encoding="utf-8"))
    man, con, ens, val = J("manifiesto.json"), J("conciliacion.json"), J("contraste_seace_20261223.json"), J("contraste_seace_20261224.json")
    ref = list(csv.DictReader(open(S / "conciliacion_436.csv", encoding="utf-8-sig")))
    exc = [f for f in ref if f["situacion"] != "en el historial nuevo"]
    A = man["archivos"]; L = []; w = L.append
    def tabla(cab, filas):
        w("| " + " | ".join(cab) + " |"); w("|" + "---|" * len(cab))
        for f in filas: w("| " + " | ".join("" if x is None else f"{x:,.2f}" if isinstance(x, float) else str(x) for x in f) + " |")
        w("")
    w("# Historial oficial de contrataciones 2023-2026\n")
    w(f"Fuente: portal de Contrataciones Abiertas del OECE. {len(A)} paquetes mensuales, {sum(a['bytes'] for a in A)/1e6:,.0f} MB, "
      f"{sum(a['coincide_sello_oficial']!='NO' for a in A)} con el SHA-256 publicado por el OECE, {len(man['fallos'])} fallos. Detalle en `manifiesto.json`.\n")
    w("## Fechas máximas\n")
    m = u("SELECT MAX(fecha_convocatoria),MAX(fecha_actualizacion),COUNT(*) FROM universo"); r = u("SELECT MAX(fecha_convocatoria),MAX(fecha_actualizacion),COUNT(*) FROM procesos")
    tabla(["", "última convocatoria", "última actualización", "procesos"], [("Todo el Estado", m[0], m[1][:10], m[2]), ("Rubro", r[0], r[1][:10], r[2])])
    w("## Cobertura por año de convocatoria (rubro)\n")
    tabla(["año", "procesos", "con adjudicación", "con adjudicación vigente", "posibles duplicados", "confianza baja"],
      q("""SELECT substr(fecha_convocatoria,1,4) a,COUNT(*),SUM(n_adjudicaciones>0),
           SUM(ocid IN (SELECT ocid FROM adjudicado_vigente)),SUM(posible_duplicado),SUM(confianza_rubro='baja') FROM procesos GROUP BY 1"""))
    w("### Por mes\n")
    mes = {k: n for k, n in q("SELECT substr(fecha_convocatoria,1,7),COUNT(*) FROM procesos GROUP BY 1")}; an = sorted({k[:4] for k in mes if k})
    tabla(["año"] + [f"{i:02}" for i in range(1, 13)], [[a] + [mes.get(f"{a}-{i:02}", 0) for i in range(1, 13)] for a in an])
    w("### Por categoría\n"); tabla(["categoría", "procesos"], q("SELECT categoria_rubro,COUNT(*) FROM procesos GROUP BY 1 ORDER BY 2 DESC"))
    w("## Monto adjudicado\n\nSolo la vista `adjudicado_vigente` es apta para sumar. No se convierten monedas.\n")
    tabla(["año", "moneda", "confianza", "procesos", "monto"], q("SELECT substr(fecha_convocatoria,1,4),moneda,confianza_rubro,COUNT(DISTINCT ocid),SUM(monto) FROM adjudicado_vigente GROUP BY 1,2,3"))
    w("Ítems adjudicados según su situación:\n"); tabla(["situación", "moneda", "ítems", "monto"], q("SELECT situacion,moneda,COUNT(*),SUM(monto) FROM adjudicacion_items GROUP BY 1,2"))
    w("- `repetida_por_la_fuente`: el OECE publica la misma adjudicación otra vez con el proveedor comodín 99999999999.\n- `sin_efecto`: el ítem figura hoy nulo, desierto, cancelado o retrotraído.\n- `reemplazada`: otra adjudicación del mismo ítem llegó a contrato.\n- `dudosa`: la fuente no permite decidir.\n")
    w("## Conciliación con los 436 registros anteriores\n")
    for k, t in (("situacion", "Situación"), ("fecha", "Fecha anterior frente a la convocatoria oficial"), ("monto", "Monto"), ("ganador", "Ganador")):
        w(f"**{t}**\n"); tabla(["resultado", "registros"], sorted(con[k].items(), key=lambda x: -x[1]))
    w(f"La fecha anterior es igual a la fecha de actualización oficial actual en {sum(f['fecha_en_referencia']==f['fecha_actualizacion_oficial'] for f in ref)} de {len(ref)} registros, y a la de convocatoria en {con['fecha'].get('igual', 0)}: "
      "la base anterior guardaba la fecha de actualización.\n")
    w(f"Procesos del rubro que no estaban en la base anterior: {r[2]-con['situacion']['en el historial nuevo']}.\n")
    w("### Excluidos, para revisar\n")
    w(f"`excluidos_de_la_referencia.csv` lista {len(exc)} registros con su motivo. Los {con['situacion'].get('excluido por el filtro', 0)} descartados por el filtro sumaban S/ {con['monto_excluido_por_filtro']:,.2f}. Los más grandes:\n")
    tabla(["monto anterior", "objeto"], [(float(f["monto_referencia"]), f["objeto"][:110].replace("|", "/")) for f in sorted((f for f in exc if f["situacion"] == "excluido por el filtro" and f["monto_referencia"]), key=lambda f: -float(f["monto_referencia"]))[:6]])
    w("Los convocados antes de 2023 son reales, pero quedan fuera del período; su fecha oficial está en el CSV.\n")
    w("## Conciliación con el Excel de postores (88 procesos)\n")
    for k in ("situacion", "fecha", "monto", "postores", "ganador"):
        w(f"**{k}**\n"); tabla(["resultado", "procesos"], [(a or "sin emparejar", b) for a, b in sorted(con["postores_88"][k].items(), key=lambda x: -x[1])])
    w("## Contraste con las fichas de SEACE\n")
    w("La primera muestra sirvió para corregir la fecha de convocatoria; por eso se validó con otra distinta. Los porcentajes se calculan solo sobre lo comparable.\n")
    for t, x in (("Muestra de validación (semilla 20261224)", val), ("Muestra de ensayo (semilla 20261223)", ens)):
        rs = x["respuesta"]; w(f"**{t}**: {x['muestra']} procesos, {rs.get('si',0)} fichas correctas, {rs.get('no',0)} sin respuesta, {rs.get('otro proceso',0)} abrieron otro proceso.\n")
        tabla(["campo", "coincide", "difiere", "no comparable", "% de coincidencia"], [(k, v.get("coincide", 0), v.get("difiere", 0), v.get("no comparable", 0),
              f"{100*v.get('coincide',0)/max(1, v.get('coincide',0)+v.get('difiere',0)):.0f}%") for k, v in x["campos"].items()])
    w("La ficha de SEACE no publica el ganador ni la moneda: esos dos campos **no** quedaron verificados por esta vía.\n")
    w("## Duplicados\n")
    w("El mismo código de proceso (ocid) no aparece en dos paquetes. {} registros, en {} grupos, repiten nomenclatura y entidad con otro ocid: suelen ser versiones anuladas o reiniciadas. Están marcados, no borrados (`duplicados`).\n".format(*u("SELECT COUNT(*),COUNT(DISTINCT nomenclatura||'|'||entidad) FROM duplicados")))
    w("## Límites\n")
    o = u("SELECT SUM(n_postores_ocultos>0),SUM(n_postores_ocultos),SUM(protegido_por_ley),SUM(n_postores+n_postores_ocultos=0) FROM procesos")
    w(f"- **Postores ocultos:** el OECE enmascara {o[1]} participaciones en {o[0]} procesos con nombres sin sentido. Están marcadas `OCULTO_POR_LA_FUENTE`, sin nombre. {o[3]} procesos no traen ningún postor y {o[2]} figuran como protegidos por ley.")
    w(f"- **Consorcios:** {u('SELECT COUNT(*) FROM postores WHERE tipo_id=?', 'CODIGO_INTERNO_SEACE')} participaciones traen un código interno del SEACE en lugar de RUC.")
    w(f"- **Fechas:** en {u('SELECT COUNT(*) FROM procesos WHERE fecha_convocatoria<>fecha_publicacion')} procesos la publicación y la convocatoria son distintas; se guardan ambas. En {u('SELECT COUNT(*) FROM procesos WHERE anio_nomenclatura<>substr(fecha_convocatoria,1,4)')} el año del código no es el de la convocatoria. El campo de origen está en `campo_fecha_convocatoria` ({', '.join(f'{a}: {b}' for a, b in q('SELECT campo_fecha_convocatoria,COUNT(*) FROM procesos GROUP BY 1'))}).")
    w("- **Rubro:** es un filtro por palabras. `confianza_rubro='baja'` marca términos dispersos e instrumentos de laboratorio con pantalla. Una confianza alta no garantiza que todo el monto sea del rubro: hay compras de varios productos.")
    w(f"- **Posibles omitidos:** {u('SELECT SUM(rubro_solo_por_cubso) FROM universo')} procesos coinciden solo por el nombre del catálogo CUBSO, no por su descripción. No se incluyeron; están en `universo` con `rubro_solo_por_cubso=1`.")
    w("- **Enlaces:** el número del ocid no siempre es el idProceso de SEACE; en la muestra de ensayo 2 de 40 abrieron un proceso ajeno de 2008. `url_proceso` hereda ese riesgo.")
    w(f"- **Alcance del contraste:** solo los procesos con ocid numérico se pueden abrir en SEACE; {u('SELECT SUM(id_seace IS NULL) FROM procesos')} de los {r[2]} no lo tienen y no entraron en las muestras. SEACE y OECE comparten origen: el contraste detecta errores de extracción, no errores de lo que registró la entidad.")
    w("- **Marca:** la fuente no la publica y no se dedujo.")
    w("- **TLS:** las descargas del OECE usaron verificación de certificado. La consulta a SEACE (`src/ficha_seace.py`, código previo del proyecto) no la usa.")
    w("- **Meses recientes:** los últimos procesos siguen en curso; sus adjudicaciones todavía cambiarán.\n")
    w("## Reproducir\n\nCon el Python de `.venv`, en orden, desde `src/historial_oficial/`: `descargar.py`, `construir.py`, `conciliar.py`, `contrastar.py`, `informe.py`.")
    (S / "INFORME.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
