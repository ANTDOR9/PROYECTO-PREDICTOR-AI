"""Escribe el resumen semanal en Word y en Excel. Solo da formato: todos los datos llegan ya calculados."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from abiertas import NO, OFERTAR, PASAR, PC, REGLAS, REVISAR, SI

AZUL, GRIS = "1F3A5F", "5B6573"
COLOR = {OFERTAR: "D8EFD9", REVISAR: "FFF1CC", PASAR: "E8EAED", SI: "D8EFD9", NO: "F8D7D4", PC: "FFF1CC"}
SD = "Sin dato"
MESES = "enero febrero marzo abril mayo junio julio agosto setiembre octubre noviembre diciembre".split()

soles = lambda x: SD if x in (None, "") else f"S/ {x:,.0f}"
dia = lambda x, hora=False: SD if not x else (x.strftime("%d/%m/%Y %H:%M") if hora else x.strftime("%d/%m/%Y"))
iso = lambda s: SD if not s else "/".join(reversed(str(s)[:10].split("-")))
_MENOR = {"De", "Del", "La", "Las", "Los", "El", "Y", "E", "En"}
nombre = lambda s: " ".join(p.lower() if i and p in _MENOR else p for i, p in enumerate(str(s).title().split()))
si = lambda s: {"True": "Sí", "False": "No", "—": SD}.get(str(s), str(s))
marca = lambda m: SD if not m or str(m).lower() == "sin evidencia" else m
larga = lambda d: f"{d.day} de {MESES[d.month - 1]} de {d.year}"
oracion = lambda s: s if not s or not s.isupper() else s.capitalize()


def pide(a):
    """«5 de 86" y 1 de 65"», con aviso si salió de OCR."""
    if not a["pantallas"]: return SD
    t = " y ".join((f"{q} de {z:g}\"" if q else f"{z:g}\" (cantidad sin dato)") for q, z, *_ in a["pantallas"])
    return t + (" (por confirmar: leído de un escaneo)" if any(p[3] == "ocr" for p in a["pantallas"]) else "")


def flojos(a):
    """Exigencias que BTOUCH no cumple o, en lo leído de un escaneo, parece no cumplir."""
    return "; ".join(f"{x['exigencia'].lower()} (piden {x['pide']}, BTOUCH {si(x['btouch'])}, pág. {x['pagina']})" for x in a["btouch"] if x["resultado"] == NO or "parece: no cumple" in x["nota"])


def encontrado(otros):
    g = {}
    for t, n, _ in otros: g.setdefault(t.replace("pantallas", "pantalla").replace("televisores", "televisor"), []).append(n)
    return ", ".join(t + (f" (pág. {', '.join(str(x) for x in sorted(set(q for q in n if q))[:4])})" if any(n) else "") for t, n in g.items())


def conteo(a):
    n = {k: sum(x["resultado"] == k for x in a["btouch"]) for k in (SI, NO, PC)}
    pc = [x for x in a["btouch"] if x["resultado"] == PC]
    ocr = sum("parece: cumple" in x["nota"] for x in pc); mal = sum("parece: no cumple" in x["nota"] for x in pc)
    return n, ocr, mal


def pocas_palabras(D):
    A = D["abiertas"]; I = [a for a in A if a["pide_interactiva"]]; out = []
    if not I: out.append(f"Hoy no hay ninguna licitación abierta en el SEACE que pida pantallas interactivas. Se abrieron las bases de {len(A)} compras que podían incluirlas.")
    else:
        out.append((f"Hay {len(I)} licitaciones abiertas que piden pantallas interactivas." if len(I) > 1 else "Hay 1 licitación abierta que pide pantallas interactivas.") + f" Se revisaron {D['total_abiertas']:,} procesos abiertos y se abrieron las bases de {len(A)}.")
        for a in I: out.append(f"{a['sugerencia']}: {nombre(a['entidad'])} pide {pide(a)}. Ofertas el {dia(a['ofertas'])}.")
    c = D["cambios"]
    if D["antes"] is None: out.append("Es el primer resumen: todavía no hay con qué comparar.")
    else: out.append(f"Desde el {iso(D['antes']['fecha'])} hubo {len(c)} cambio{'s' * (len(c) != 1)} en las compras de pantallas interactivas." if c else f"Desde el {iso(D['antes']['fecha'])} no cambió ninguna compra de pantallas interactivas.")
    p = D["posicion"]
    out.append(f"Brighter lleva {p['ganadas']} compras ganadas por {soles(p['monto'])} desde 2023: {p['parte']:.1%} del mercado" + (f", puesto {p['puesto']} de {p['ganadores']}." if p["puesto"] else "."))
    f = [n for n, e in D["fuentes"] if not e.get("ok")]
    if f: out.append("Ojo: esta vez no se pudo actualizar " + ", ".join(f) + ". Se usan los datos anteriores, con su fecha.")
    return out


# =================================================================== Word
def word(D, ruta):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor
    d = Document(); s = d.sections[0]; s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2); s.top_margin = s.bottom_margin = Cm(1.9)
    for n, tam, col, an, de in (("Normal", 10.5, None, 0, 5), ("Title", 22, AZUL, 0, 2), ("Heading 1", 14.5, AZUL, 15, 5), ("Heading 2", 12, AZUL, 11, 3)):
        e = d.styles[n]; e.font.name = "Calibri"; e.font.size = Pt(tam); rf = e.element.get_or_add_rPr().get_or_add_rFonts()
        for a in ("ascii", "hAnsi", "eastAsia", "cs"): rf.set(qn("w:" + a), "Calibri")
        for a in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"): rf.attrib.pop(qn("w:" + a), None)
        if col: e.font.color.rgb = RGBColor.from_string(col); e.font.bold = True
        e.paragraph_format.space_before, e.paragraph_format.space_after = Pt(an), Pt(de)
        if n.startswith("Head"): e.paragraph_format.keep_with_next = True
    b = d.styles["Title"].element.pPr.find(qn("w:pBdr"))
    if b is not None: d.styles["Title"].element.pPr.remove(b)

    def fondo(c, h):
        x = OxmlElement("w:shd"); x.set(qn("w:val"), "clear"); x.set(qn("w:color"), "auto"); x.set(qn("w:fill"), h); c._tc.get_or_add_tcPr().append(x)

    def enlace(p, txt, url, tam=9.5):
        r = d.part.relate_to(url, RT.HYPERLINK, is_external=True); h = OxmlElement("w:hyperlink"); h.set(qn("r:id"), r); p._p.append(h)
        q = p.add_run(txt); q.font.size = Pt(tam); q.font.underline = True; q.font.color.rgb = RGBColor.from_string("1155CC"); h.append(q._r)

    def nota(t):
        p = d.add_paragraph(); r = p.add_run(t); r.font.size = Pt(9); r.font.color.rgb = RGBColor.from_string(GRIS); return p

    def tabla(cab, filas, anchos, color=None, tam=9, der=()):
        t = d.add_table(rows=1, cols=len(cab)); t.style = "Table Grid"; t.autofit = False
        def pon(c, v, neg=False, blanco=False, dcha=False):
            p = c.paragraphs[0]; p.paragraph_format.space_after = Pt(1)
            if dcha: p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            if isinstance(v, tuple): enlace(p, v[0], v[1], tam); return
            r = p.add_run(str(v)); r.font.size = Pt(tam); r.bold = neg
            if blanco: r.font.color.rgb = RGBColor(255, 255, 255)
        for c, v in zip(t.rows[0].cells, cab): pon(c, v, True, True); fondo(c, AZUL)
        h = OxmlElement("w:tblHeader"); h.set(qn("w:val"), "true"); t.rows[0]._tr.get_or_add_trPr().append(h)
        for f in filas:
            w = t.add_row(); x = OxmlElement("w:cantSplit"); w._tr.get_or_add_trPr().append(x)
            for i, (c, v) in enumerate(zip(w.cells, f)):
                pon(c, v, v in COLOR, dcha=i in der)
                if v in COLOR: fondo(c, COLOR[v])
        for w in t.rows:
            for c, a in zip(w.cells, anchos): c.width = Cm(a)
        e = d.add_paragraph(); e.paragraph_format.space_after = Pt(0); e.paragraph_format.line_spacing = Pt(7); return t

    hoy = D["hoy"]; A = D["abiertas"]; I = [a for a in A if a["pide_interactiva"]]; O = [a for a in A if not a["pide_interactiva"]]
    d.add_paragraph("Resumen semanal: pantallas interactivas", style="Title")
    nota(f"Brighter Perú · {larga(hoy)} · Compras del Estado publicadas en el SEACE")
    d.add_heading("En pocas palabras", 1)
    for t in pocas_palabras(D): d.add_paragraph(t, style="List Bullet")

    d.add_heading("1. Licitaciones abiertas que piden pantallas interactivas", 1)
    if not I: d.add_paragraph("Ninguna hoy. No se agrega ninguna de relleno.")
    else:
        tabla(["Entidad y lugar", "Pantallas que pide", "Fechas límite", "Sugerencia", "SEACE"], [[f"{nombre(a['entidad'])}\n{a['lugar'] or SD}\n{a['nomenclatura']}", pide(a), f"Registro: {dia(a['cierre'], True)}\nOfertas: {dia(a['ofertas'])}", a["sugerencia"], ("Ver ficha", a["enlace"])] for a in I], [6, 4, 3.6, 1.9, 1.5])
    for a in I:
        d.add_heading(f"{nombre(a['entidad'])}: {pide(a).split(' (por')[0]}", 2)
        p = d.add_paragraph(); p.add_run(f"{a['sugerencia']}. ").bold = True; p.add_run(a["motivo"])
        if flojos(a): p = d.add_paragraph(); p.add_run("Ojo, parece no cumplir: ").bold = True; p.add_run(flojos(a) + ".")
        d.add_paragraph(f"Compra: {oracion(a['objeto'])}")
        if a["fin_consultas"]: d.add_paragraph(f"Consultas y observaciones: hasta el {dia(a['fin_consultas'], True)}" + (" (todavía hay plazo)." if a["fin_consultas"] >= D["ahora"] else " (ya cerró)."))
        n, bien, mal = conteo(a)
        if a["btouch"]:
            d.add_paragraph(f"¿BTOUCH cumple? Se comparó {len(a['btouch'])} exigencias con {a['modelo']}: {n[SI]} cumple, {n[NO]} no cumple, {n[PC]} por confirmar." + (f" De las que faltan confirmar, {bien} parecen cumplir y {mal} no, pero salen de un escaneo y hay que verlas en la página indicada." if bien or mal else "") + (f" {sum(bool(x.get('falta_ficha')) for x in a['btouch'])} espera ficha del fabricante." if any(x.get("falta_ficha") for x in a["btouch"]) else ""))
            tabla(["Exigencia", "Qué piden (página)", "BTOUCH", "Resultado"], [[f"{x['exigencia']}\n({x['pulgadas']:g}\")", f"«{x['cita']}»" + (f" (pág. {x['pagina']}{', leído a mano' if x['origen'] == 'mano' else ''})" if x["pagina"] else ""), si(x["btouch"]) + (f" en su ficha. {x['nota']}" if x.get("falta_ficha") else ""), x["resultado"]] for x in a["btouch"]], [3.3, 7.6, 3.8, 2.3], tam=8.5)
            nota("Página = la del archivo PDF de las bases" + (f" («{a['bases']}»)." if a["bases"] else ".") + " Esta comparación revisa solo la pantalla: no revisa experiencia, plazos ni los demás bienes del paquete.")
        for v in a["avisos"]: nota("• " + v)
        q = D["parecidas"].get(a["id"]) or []
        d.add_paragraph().add_run("Compras parecidas ya adjudicadas").bold = True
        if q: tabla(["Compra", "Tamaño", "Cant.", "Por pantalla", "Qué incluía ese precio"], [[f"{nombre(r['entidad'])}, {iso(r['fecha'])}", f"{r['pulgadas']}\"" if r["pulgadas"] else SD, f"{r['cantidad']:g}", soles(r["por_pantalla"]), f"{r['clase']}. {r['incluye']}"] for r in q], [5.2, 1.6, 1.3, 2.4, 6.5], tam=8.5, der=(2, 3))
        else: d.add_paragraph("No hay compras del mismo tamaño con cantidad y monto conocidos.")
        r = D["rivales"].get(a["id"]) or []
        d.add_paragraph().add_run("Rivales probables").bold = True
        if r:
            tabla(["Empresa", "Prob. de registrarse", "Veces registrada", "Ofertó (con acta)", "Ganó"], [[x["empresa"], f"{x['prob_registro']:.0%}", x["registros"], f"{x['ofertas']} de {x['con_acta']}", x["ganadas"]] for x in r], [7, 3, 2.6, 2.8, 1.6], tam=8.5, der=(1, 2, 3, 4))
            nota("El programa estima quién se registra, no quién oferta: la mayoría de inscritos nunca presenta propuesta. En la prueba con datos de 2026 no superó con claridad a un simple conteo de quién aparece más. Úselo como lista para vigilar.")

    d.add_heading("2. Otras compras abiertas que se revisaron", 1)
    if O: tabla(["Entidad y compra", "Qué se encontró en las bases", "Cierre", "Sugerencia", "SEACE"], [[f"{nombre(a['entidad'])}\n{a['nomenclatura']}", a["motivo"] + (f" Encontrado: {encontrado(a['otros'])}." if a["otros"] else "") + (f" Los nombra en la pág. {a['mencion']['pagina']}." if a["mencion"] and a["regla"] in "45" else ""), dia(a["cierre"]), a["sugerencia"], ("Ver ficha", a["enlace"])] for a in O], [5.4, 6.6, 2, 1.8, 1.4], tam=8.5)
    else: d.add_paragraph("Ninguna.")
    if D["posibles"]: nota(f"Hay {len(D['posibles'])} compra(s) más de equipos en general cuyo título no apunta a pantallas; no se abrieron. Están en el Excel, hoja «No abiertas».")

    d.add_heading("3. Qué cambió desde la vez anterior", 1)
    if D["antes"] is None: d.add_paragraph("Es el primer resumen: no hay uno anterior para comparar.")
    elif not D["cambios"]: d.add_paragraph(f"Nada nuevo desde el {iso(D['antes']['fecha'])}.")
    else: tabla(["Qué pasó", "Compra"], [[t, x] for t, x, _ in D["cambios"][:20]], [3.6, 13.4])
    if len(D["cambios"]) > 20: nota(f"Se muestran 20 de {len(D['cambios'])}; el resto está en el Excel.")

    d.add_heading("4. Cómo va Brighter", 1); p = D["posicion"]
    tabla(["Desde 2023, compras de pantallas interactivas", "Hoy"], [["Compras convocadas / adjudicadas", f"{p['compras']} / {p['adjudicadas']}"], ["Monto adjudicado en total", soles(p["monto_mercado"])], ["Brighter participó", p["participo"]], ["Brighter ofertó (según actas)", p["oferto"]], ["Brighter ganó", f"{p['ganadas']} por {soles(p['monto'])}"], ["Parte del mercado", f"{p['parte']:.1%}"], ["Puesto por monto ganado", f"{p['puesto'] or SD} de {p['ganadores']}"]], [11, 6], der=(1,))
    nota("Incluye la compra de Yarabamba (S/ 1,506,000), cuyo contrato fue resuelto y está en arbitraje." if D.get("yarabamba") else "Montos de adjudicaciones vigentes publicadas en el SEACE.")

    d.add_heading("5. De cuándo son los datos", 1)
    tabla(["Fuente", "Última descarga", "Dato más reciente", "Estado"], [[n, iso(e.get("bajado")), iso(e.get("datos_al")), "Al día" if e.get("ok") else "Falló esta vez: se usa lo anterior"] for n, e in D["fuentes"]], [6.5, 3.3, 3.5, 3.7])
    d.add_heading("6. Cómo se decide la sugerencia", 1)
    d.add_paragraph("Son reglas fijas; ninguna inteligencia artificial decide. Se aplica la primera que corresponda:")
    tabla(["N.º", "Regla", "Sugerencia"], [[n, m, s_] for n, s_, m in REGLAS], [1.1, 13.4, 2.5], tam=8.5)
    nota("Límites: las comparaciones de precios (compras pequeñas) pueden no aparecer en la lista de abiertas del SEACE. Los datos «por confirmar» deben verse en las bases antes de decidir.")
    pie = s.footer.paragraphs[0]; pie.alignment = WD_ALIGN_PARAGRAPH.CENTER; r = pie.add_run(f"Resumen semanal · {dia(hoy)} · página "); r.font.size = Pt(8)
    r = pie.add_run(); r.font.size = Pt(8)
    for tipo, txt in (("begin", None), (None, "PAGE"), ("end", None)):
        x = OxmlElement("w:fldChar" if tipo else "w:instrText")
        if tipo: x.set(qn("w:fldCharType"), tipo)
        else: x.text = txt
        r._r.append(x)
    d.core_properties.author = "Brighter Perú"; d.core_properties.title = "Resumen semanal: pantallas interactivas"; d.save(ruta)


# =================================================================== Excel
def excel(D, ruta):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L
    wb = Workbook(); wb.remove(wb.active); F = "Arial"; raya = Border(bottom=Side(style="thin", color="D5D9DE")); rel = lambda h: PatternFill("solid", fgColor=h)

    def hoja(nom, titulo, nota, cab, filas, anchos, fmt=None, tab=None):
        w = wb.create_sheet(nom); w.sheet_view.showGridLines = False; w["A1"] = titulo; w["A1"].font = Font(name=F, size=14, bold=True, color=AZUL); w["A2"] = nota; w["A2"].font = Font(name=F, size=9, color=GRIS)
        w["A2"].alignment = Alignment(wrap_text=True, vertical="top"); w.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max(2, len(cab))); w.row_dimensions[2].height = 14 * (1 + len(nota) // max(40, int(sum(anchos) * 1.05)))
        if tab: w.sheet_properties.tabColor = tab
        for j, c in enumerate(cab, 1):
            x = w.cell(4, j, c); x.font = Font(name=F, size=10, bold=True, color="FFFFFF"); x.fill = rel(AZUL); x.alignment = Alignment(wrap_text=True, vertical="center"); w.column_dimensions[L(j)].width = anchos[j - 1] + 3
        w.row_dimensions[4].height = 14 * max(1 + len(c) // max(1, int(a * .8)) for c, a in zip(cab, anchos)) + 4
        for i, f in enumerate(filas, 5):
            alto = 1
            for j, v in enumerate(f, 1):
                x = w.cell(i, j); x.font = Font(name=F, size=10)
                if isinstance(v, tuple): x.value, x.hyperlink = v; x.font = Font(name=F, size=10, color="1155CC", underline="single")
                else: x.value = v
                x.alignment = Alignment(wrap_text=True, vertical="top", horizontal="right" if isinstance(v, (int, float)) or str(v).startswith("=") else "left", indent=1); x.border = raya
                if (fmt or {}).get(j) and isinstance(v, (int, float, dt.date)) or (fmt or {}).get(j) and str(v).startswith("="): x.number_format = fmt[j]
                if isinstance(v, str) and v in COLOR: x.fill = rel(COLOR[v]); x.font = Font(name=F, size=10, bold=True)
                if isinstance(v, str) and not v.startswith("="): alto = max(alto, sum(1 + int(len(q) * 1.12) // max(1, int(anchos[j - 1])) for q in v.split("\n")))
            w.row_dimensions[i].height = min(400, 13.5 * alto + 3)
        if not filas: w.cell(5, 1, "Ninguna.").font = Font(name=F, size=10)
        else: w.auto_filter.ref = f"A4:{L(len(cab))}{4 + len(filas)}"
        w.freeze_panes = "B5" if len(cab) > 4 else "A5"; w.page_setup.orientation = "landscape"; w.page_setup.paperSize = 9; w.page_setup.fitToWidth, w.page_setup.fitToHeight = 1, 0; w.sheet_properties.pageSetUpPr.fitToPage = True; w.print_title_rows = "4:4"
        return w
    A = D["abiertas"]; I = [a for a in A if a["pide_interactiva"]]; FE, SO = "dd/mm/yyyy", '"S/" #,##0'; f_ = lambda x: x.replace(hour=0, minute=0) if x else SD
    hoja("Resumen", "Resumen semanal: pantallas interactivas", f"{larga(D['hoy'])}. Compras del Estado publicadas en el SEACE.", ["En pocas palabras"], [[t] for t in pocas_palabras(D)], [120])
    hoja("Abiertas hoy", "Licitaciones abiertas revisadas", "Primero las que piden pantallas interactivas. Fechas tomadas de la ficha del SEACE.",
         ["Entidad", "Lugar", "Compra", "¿Pide pantallas interactivas?", "Pantallas", "Total de pantallas", "Cierre del registro", "Presentación de ofertas", "Sugerencia", "Motivo", "Regla", "Contraste con la ficha", "Páginas leídas", "De ellas, por OCR", "Avisos", "Código", "Ficha SEACE"],
         [[nombre(a["entidad"]), a["lugar"] or SD, oracion(a["objeto"]), {True: "Sí", False: "No", None: "Sin dato"}[a["pide_interactiva"]], pide(a) if a["pide_interactiva"] else "No aplica", (a["cantidad"] or SD) if a["pide_interactiva"] else "No aplica", f_(a["cierre"]), f_(a["ofertas"]), a["sugerencia"], a["motivo"], int(a["regla"]), a["contraste"], a["paginas"], a["por_ocr"], " ".join(([f"Parece no cumplir: {flojos(a)}."] if flojos(a) else []) + a["avisos"]) or "—", a["nomenclatura"], ("Ver ficha", a["enlace"])] for a in sorted(A, key=lambda a: not a["pide_interactiva"])],
         [30, 14, 40, 14, 26, 11, 13, 13, 14, 42, 8, 24, 10, 10, 40, 30, 12], {7: FE, 8: FE}, "2E7D32")
    hoja("BTOUCH cláusula por cláusula", "¿BTOUCH cumple lo que piden?", "«Por confirmar» no es un sí ni un no: hay que ver la página. Todo lo leído de un escaneo (OCR) queda por confirmar. Solo se revisa la pantalla.",
         ["Entidad", "Tamaño (pulgadas)", "Modelo BTOUCH", "Exigencia", "Qué piden", "Texto de las bases", "Página del PDF", "Qué ofrece BTOUCH", "Resultado", "Nota", "Lectura", "Código"],
         [[nombre(a["entidad"]), x["pulgadas"], x["modelo"], x["exigencia"], si(x["pide"]), x["cita"], x["pagina"] or "Word, sin páginas", si(x["btouch"]), x["resultado"], x["nota"] or "—", "Leído a mano" if x["origen"] == "mano" else "Escaneo (OCR)" if x["origen"] == "ocr" else "Texto del archivo", a["nomenclatura"]] for a in I for x in a["btouch"]], [28, 11, 20, 20, 24, 46, 11, 28, 15, 40, 16, 30])
    vis, par = set(), []
    for a in I:
        for r in D["parecidas"].get(a["id"]) or []:
            if r["ocid"] not in vis: vis.add(r["ocid"]); par.append(r)
    ref = [r for r in D["referencia"] if r["ocid"] not in vis]
    hoja("Compras parecidas", "Compras parecidas y qué incluía cada precio", "Monto adjudicado vigente entre pantallas. Cuando «Qué incluye» dice «otros bienes», el precio por pantalla está inflado y no sirve para comparar directo.",
         ["Fecha", "Entidad", "Región", "Pulgadas", "Pantallas", "Monto adjudicado", "Por pantalla", "¿Solo pantalla?", "Qué incluía", "Marca y modelo", "Ganador", "¿Parecida a una abierta hoy?", "Código", "Ficha"],
         [[iso(r["fecha"]), nombre(r["entidad"]), (r["departamento"] or SD).title(), r["pulgadas"] or SD, r["cantidad"], r["monto"], round(r["por_pantalla"], 2), r["clase"], r["incluye"], r["marca"] or SD, " / ".join(g[1] for g in r["ganadores"]) or SD, "Sí" if r["ocid"] in vis else "No", r["nomenclatura"], ("Ver ficha", r["enlace"]) if r["enlace"] else SD] for r in par + ref], [12, 34, 14, 10, 10, 16, 14, 20, 40, 24, 34, 14, 30, 11], {6: SO, 7: SO})
    hoja("Rivales", "Rivales", "Arriba, quién probablemente se REGISTRE en cada abierta. Registrarse no es ofertar. «Ofertó» sale de las actas leídas, no de una estimación.",
         ["Para", "Empresa", "RUC", "Probabilidad de registrarse", "Veces registrada", "Con acta leída", "Ofertó", "Ganó", "Marca conocida"],
         [[nombre(a["entidad"]), x["empresa"], x["ruc"], round(x["prob_registro"], 3), x["registros"], x["con_acta"], x["ofertas"], x["ganadas"], marca(x["marca"])] for a in I for x in D["rivales"].get(a["id"]) or []] + [["Los que más ofertaron desde 2023", x["empresa"], x["ruc"], "No aplica", x["participaciones"], x["procesos_con_acta"], x["ofertas_conocidas"], x["adjudicadas"], marca(x["marca_pantalla"])] for x in D["ofertan"]], [32, 42, 14, 14, 12, 12, 10, 9, 26], {4: "0%"})
    hoja("Qué cambió", "Qué cambió desde la vez anterior", f"Comparado con los datos al {iso(D['antes']['fecha'])}." if D["antes"] else "Es el primer resumen: no hay uno anterior.", ["Qué pasó", "Compra", "Ficha"], [[t, x, ("Ver ficha", u) if u else "—"] for t, x, u in D["cambios"]], [26, 110, 12])
    p = D["posicion"]
    w = hoja("Brighter", "Cómo va Brighter", "Compras de pantallas interactivas desde 2023, montos vigentes en soles." + (" Incluye Yarabamba (S/ 1,506,000), con contrato resuelto y en arbitraje." if D.get("yarabamba") else ""), ["Dato", "Valor", "Cómo se calcula"],
             [["Compras convocadas", p["compras"], "Revisadas una por una en el estudio, más las nuevas"], ["Compras adjudicadas", p["adjudicadas"], "Con adjudicación vigente"], ["Monto del mercado", p["monto_mercado"], "Suma de adjudicaciones vigentes"], ["Brighter participó", p["participo"], "Registrada u ofertó, sola o en consorcio"], ["Brighter ofertó", p["oferto"], "Según las actas leídas"], ["Brighter ganó", p["ganadas"], "Adjudicaciones vigentes"], ["Monto ganado por Brighter", p["monto"], "Adjudicaciones vigentes"], ["Parte del mercado", "=B11/B7", "Monto ganado ÷ monto del mercado"], ["Puesto por monto", p["puesto"] or SD, f"Entre {p['ganadores']} ganadores"]] + [[f"N.º {i}: {n}", m, f"{k} compra(s) ganadas"] for i, (n, m, k) in enumerate(p["primeros"], 1)], [48, 18, 52])
    for c in ("B7", "B11", *(f"B{i}" for i in range(14, 14 + len(p["primeros"])))): w[c].number_format = SO
    w["B12"].number_format = "0.0%"
    hoja("No abiertas", "Compras de equipos en general que no se abrieron", "Su título no apunta a pantallas. Se listan por si alguna le suena conocida.", ["Cierre", "Entidad", "Compra", "Código", "Ficha"], [[str(x["fecha_fin_inscripcion"])[:10], nombre(x["entidad"]), oracion(x["descripcion"]), x["nomenclatura"], ("Ver ficha", x["enlace"])] for x in D["posibles"]], [12, 40, 70, 32, 12])
    hoja("Fuentes", "De cuándo son los datos", "Si una fuente falla, se conserva lo anterior y aquí queda dicho.", ["Fuente", "Última descarga correcta", "Dato más reciente", "¿Al día?", "Detalle"], [[n, iso(e.get("bajado")), iso(e.get("datos_al")), "Sí" if e.get("ok") else "No: falló esta vez", e.get("detalle", "")] for n, e in D["fuentes"]], [32, 18, 18, 18, 80])
    hoja("Reglas", "Cómo se decide la sugerencia", "Reglas fijas, en orden. Se aplica la primera que corresponda. Ninguna IA decide.", ["N.º", "Sugerencia", "Regla"], [[int(n), s, m] for n, s, m in REGLAS], [7, 16, 100])
    li = D.get("lista")
    if li:
        fil = []
        for lin, tams in (("Clásica sin OPS", li["clasica_sin_ops"]), ("HUB 98\" sin OPS", li["hub_sin_ops"])):
            for t, pr in tams.items():
                q = [r for r in D["referencia_toda"] if r["clase"] == "Solo pantalla" and r["pulgadas"] == int(t)]; n = 5 + len(fil)
                fil.append([lin, int(t), pr, round(sum(r["por_pantalla"] for r in q) / len(q), 2) if q else SD, len(q), f'=IF(ISNUMBER(D{n}),C{n}/D{n}-1,"{SD}")', "; ".join(f"{nombre(r['entidad'])} {iso(r['fecha'])}: {soles(r['por_pantalla'])}" for r in q) or "No hay compras de solo pantalla de este tamaño"])
        w = hoja("USO INTERNO", "USO INTERNO: no compartir fuera de Brighter", "Precios propios a gobierno con IGV (junio de 2026) frente a compras de «solo pantalla» del mismo tamaño. No es una recomendación de precio: garantía, OPS, soporte y entrega cambian el costo.", ["Línea", "Pulgadas", "Precio de lista Brighter", "Promedio pagado por el Estado", "Compras usadas", "Brighter frente al promedio", "Detalle"], fil, [18, 10, 16, 18, 11, 16, 80], {3: SO, 4: SO, 6: "+0%;-0%;0%"}, "C62828"); w["A1"].font = Font(name=F, size=14, bold=True, color="C62828")
    wb.properties.creator = "Brighter Perú"; wb.save(ruta)
