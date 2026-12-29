"""Licitaciones abiertas del rubro: ficha del SEACE, lectura de sus bases, comparación con BTOUCH y sugerencia.

La sugerencia sale de reglas fijas (REGLAS). Ninguna IA decide. Lo leído por OCR queda «por confirmar».
"""
from __future__ import annotations

import datetime as dt, hashlib, json, re, sqlite3, sys, time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
for _r in ("src/ml", "src/semanal", "src"):
    if str(RAIZ / _r) not in sys.path: sys.path.insert(0, str(RAIZ / _r))
import filtro                                                        # noqa: E402
import vigentes as V                                                 # noqa: E402

DB, CACHE = RAIZ / "data/licitaciones.db", RAIZ / "data/historial_oficial/semanal"
PAUSA = 2.0                                     # segundos entre consultas al SEACE
MAX_FICHAS = 40                                 # tope por corrida; si hay más, se dice
OFERTAR, REVISAR, PASAR = "Ofertar", "Revisar", "Dejar pasar"
SI, NO, PC = "Cumple", "No cumple", "Por confirmar"

REGLAS = [
    ("1", PASAR, "Ya cerró el registro de participantes."),
    ("2", REVISAR, "No se pudieron abrir o leer las bases: hay que verlas a mano."),
    ("3", PASAR, "Se leyeron las bases completas y no piden pantallas interactivas ni otro equipo de imagen del rubro."),
    ("4", REVISAR, "No pide pantallas interactivas, pero sí otro equipo del rubro (televisor, proyector, pantalla LED). No hay ficha BTOUCH para comparar."),
    ("5", REVISAR, "Las bases nombran pantallas interactivas, pero no se encontraron sus especificaciones: hay que ver la página a mano."),
    ("6", REVISAR, "Pide pantallas interactivas y BTOUCH no cumple alguna exigencia, pero aún se pueden presentar consultas u observaciones."),
    ("7", PASAR, "Pide pantallas interactivas, BTOUCH no cumple alguna exigencia y ya cerró el plazo de consultas."),
    ("8", REVISAR, "Pide pantallas interactivas, pero falta confirmar datos en las bases (páginas escaneadas, tamaño, o menos del 60 % de exigencias comprobadas) o falta la ficha del fabricante."),
    ("9", REVISAR, "Pide pantallas interactivas y BTOUCH cumple lo comprobado, pero quedan menos de 5 días para ofertar."),
    ("10", OFERTAR, "Pide pantallas interactivas, BTOUCH cumple todo lo comprobado (60 % o más de lo exigido) y quedan 5 días o más."),
]
#: Notas que Brighter edita a mano (carpeta local, fuera de git). No cambian ninguna ficha técnica.
DECLARADO = RAIZ / "data/fuentes/disponibilidad_declarada_brighter.json"
A_MANO = RAIZ / "data/fuentes/lecturas_a_mano.json"
MOTIVO = {n: m for n, _, m in REGLAS}

_INTER = re.compile(r"\b(?:pantalla|pizarra|panel|monitor|display|televisor|equipo)(?:es|s)?\s+(?:[\w,:]+\s+){0,3}interac\w{2,7}\b")          # «interactna», «interactlva»: errores típicos del OCR
_TACTIL = re.compile(r"\b(?:pantalla|pizarra|panel|monitor|display)(?:es|s)?\s+(?:\w+\s+){0,2}tactil(?:es)?\b")
_GRANDE = re.compile(r"\b(4\d|5\d|6\d|7\d|8\d|9\d|1[01]\d)\s*(?:\"|''|”|pulgadas|pulg\b)")
_OTROS = re.compile(r"\b(televisor(?:es)?|smart\s*tv|proyector(?:es)?\s+(?:multimedia|interactivo|laser)|videoproyector(?:es)?|video\s?wall|pantallas?\s+led|"
                    r"pantallas?\s+(?:gigantes?|publicitarias?)|pizarras?\s+(?:digital(?:es)?|electronicas?)|kioscos?\s+(?:digital|interactivo)|ecran)\b")
#: dónde buscar la frase de cada exigencia, para citar cláusula y página
_CITA = {"tamano_pulgadas": r"pulg|\"|tama[nñ]o|diagonal", "resolucion": r"3840|4k|resoluci", "brillo_cdm2": r"brillo|cd/m|nits", "contraste": r"contraste",
         "angulo_vision": r"[aá]ngulo", "tiempo_respuesta_ms": r"respuesta|latencia", "tecnologia_panel": r"panel|tecnolog", "puntos_tactiles": r"toque|puntos",
         "sistema_operativo": r"android", "certificacion_edla": r"edla", "cpu": r"cpu|procesador|n[uú]cleos", "ram_gb": r"\bram\b", "almacenamiento_gb": r"almacen|\bgb\b",
         "ops_requerido": r"\bops\b", "ops_procesador": r"intel", "altavoces_w": r"altavo|parlante|potencia", "vida_util_horas": r"vida", "garantia_meses": r"garant[ií]a"}


def fecha(s):
    m = re.match(r"(\d\d)/(\d\d)/(\d{4})(?:\s+(\d\d):(\d\d))?", str(s or ""))
    return dt.datetime(int(m[3]), int(m[2]), int(m[1]), int(m[4] or 0), int(m[5] or 0)) if m else None


def candidatas(db=DB, ahora=None):
    """(del rubro, posibles): abiertas que nombran un producto del rubro, y compras de equipos cuyo título no dice qué incluyen."""
    ahora = ahora or dt.datetime.now(); c = V.cfg()
    claves, exc = [V.norm(k) for k in c["palabras_clave"]], [V.norm(k) for k in c.get("palabras_excluir", [])]
    con = sqlite3.connect(f"file:{Path(db).as_posix()}?mode=ro", uri=True); con.row_factory = sqlite3.Row
    rub, pos = [], []
    vago = re.compile(r"\b(equipamiento|equipos?\s+(?:tecnologic|informatic|multimedia|de\s+computo|electronic|para\s+(?:los\s+|las\s+)?(?:taller|aula|laborator))\w*|aulas?|tics?|multimedia)\b")
    for r in con.execute("SELECT * FROM vigentes"):
        d = dict(r); fin = fecha(d["fecha_fin_inscripcion"])
        if not fin or fin < ahora: continue
        tx = [V.norm(t) for t in [d["descripcion"] or ""] + (d.get("texto_items") or "").split(" | ")]
        k = filtro.en_alguno(tx, claves, exc)
        if k: rub.append({**d, "clave": k})
        elif d["objeto"] == "Bien" and any(vago.search(t) for t in tx) and not any(re.search(r"medic|hospital|clinic|salud|biomedic", t) for t in tx): pos.append(d)
    con.close(); o = lambda d: fecha(d["fecha_fin_inscripcion"])
    return sorted(rub, key=o), sorted(pos, key=o)


# ------------------------------------------------------------------ lectura de bases
def leer_documento(doc):
    """[(página o None, texto, 'texto'|'ocr'|'ilegible')] de un PDF o Word."""
    import ocr, texto_office
    if doc.tipo in texto_office.TIPOS:
        t = texto_office.texto(doc.ruta, doc.tipo); return [(None, t, "texto")] if t.strip() else []
    if doc.tipo != "pdf": return []
    esc = set(ocr.paginas_escaneadas(ocr.paginas_nativas(doc.ruta))); pag, _ = ocr.texto_documento(doc.ruta)
    return [(i + 1, t, "texto" if i not in esc else "ocr" if len(t.strip()) >= 15 else "ilegible") for i, t in enumerate(pag)]


def leer_bases(docs, id_, bajar=None):
    """Baja la versión vigente de las bases (integradas si existen) y la lee. Guarda el texto para no repetir la descarga."""
    import contenedores
    if bajar is None:
        from descargar_documento import descargar as bajar
    b = [d for d in docs if "integradas" in V.norm(d["tipo_doc"])] or [d for d in docs if "bases" in V.norm(d["tipo_doc"])]
    if not b: return {"ok": False, "motivo": "la ficha no publica bases", "paginas": []}
    d = b[-1]; g = CACHE / "bases" / f"{d['filecode']}.json"
    if g.exists(): return json.loads(g.read_text(encoding="utf-8"))
    r = bajar(d["filecode"]); time.sleep(PAUSA)
    if not r.get("datos"): return {"ok": False, "motivo": f"el SEACE no entregó el archivo «{d['titulo']}»", "paginas": []}
    a = contenedores.abrir(r["datos"], CACHE / "docs" / str(id_), nombre=r["nombre"])
    if not a.ok: return {"ok": False, "motivo": a.mensaje, "paginas": []}
    pags = [(x.nombre, *p) for x in a.documentos for p in leer_documento(x)]
    s = {"ok": bool(pags), "motivo": "" if pags else "no se pudo sacar texto del archivo", "tipo": d["tipo_doc"], "titulo": d["titulo"], "paginas": pags,
         "sha256": hashlib.sha256(r["datos"]).hexdigest(), "leido": dt.date.today().isoformat()}
    if s["ok"]: g.parent.mkdir(parents=True, exist_ok=True); g.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
    return s


def cita(texto, pat, largo=170):
    """La frase que contiene la exigencia, tal como está en las bases."""
    for l in re.split(r"\n|•|(?<=[.;])\s", texto):
        if re.search(pat, l, re.I) and len(l.strip()) > 6: return re.sub(r"\s+", " ", l).strip()[:largo]
    return ""


def buscar_pantallas(pags):
    """Qué piden las bases: páginas con pantalla interactiva, y páginas con otros equipos del rubro."""
    inter, otros = [], []
    for i, (doc, n, t, orig) in enumerate(pags):
        x = re.sub(r"\s+", " ", V.norm(t))
        tac = any(_GRANDE.search(x[max(0, m.start() - 150):m.end() + 400]) for m in _TACTIL.finditer(x))
        if _INTER.search(x) or tac: inter.append(i)
        for m in _OTROS.finditer(x): otros.append((m.group(1), n, orig))
    return inter, otros


#: «5 Pantalla interactiva 86"» o «02 pantallas interactivas de 75 pulgadas»
_CUADRO = re.compile(r"\b(\d{1,3})\s*(?:unidad(?:es)?|und\.?|uds?\.?)?\s+(?:de\s+)?(?:pantalla|pizarra|panel|monitor)(?:es|s)?\s+(?:digital(?:es)?\s+)?interac\w{2,7}\s+(?:de\s+)?(\d{2,3})\s*(?:'+|\"|”|pulg)", re.I)
#: rótulo de ficha técnica: «PANTALLA DIGITAL INTERACTIVA 86" … Cantidad: 23» o «PANTALLA CANTIDAD: 5 INTERACTIVA 86"»
_ROTULO = re.compile(r"\b(?:pantalla|pizarra|panel|monitor)\w*\s+(?:digital\w*\s+)?(?:cantidad\s*:\s*(\d{1,3})\s+)?interac\w{2,7}\s+(?:de\s+)?(\d{2,3})\s*(?:'+|\"|”|pulg)(?:[^:]{0,20}(?:u\w+\s+[dc]e\s+medida)?[^:]{0,20}:?[^:]{0,40}cantidad\s*:\s*(\d{1,3}))?", re.I)


def cuadro(pags):
    """[(cantidad, pulgadas, página, origen, texto literal)] cuando las bases traen una línea que lo dice expresamente."""
    out = {}
    for _, n, t, orig in pags:
        for m in _CUADRO.finditer(re.sub(r"[ \t]+", " ", t)):
            if 40 <= int(m[2]) <= 120: out.setdefault(int(m[2]), (int(m[1]), int(m[2]), n, orig, m[0].strip()))
        for m in _ROTULO.finditer(re.sub(r"\s+", " ", t)):
            q = m[1] or m[3]
            if q and 40 <= int(m[2]) <= 120: out.setdefault(int(m[2]), (int(q), int(m[2]), n, orig, m[0].strip()[:170]))
    return sorted(out.values(), key=lambda q: -q[1])


def exigencias(pags, inter, pulgadas=None):
    """{campo: valor, cita, página, origen}. Con `pulgadas`, solo del apartado de ese tamaño; sin él, del tramo más técnico."""
    import extractor as X
    from dataclasses import asdict
    lineas = [(d, n, o, l) for d, n, t, o in pags for l in t.split("\n")]
    junto = lambda a, b: "\n".join(l[3] for l in lineas[a:b]); mejor, tramo = {}, (0, 0)
    if pulgadas:
        z = int(pulgadas); ancla = re.compile(rf"(?:interac\w{{2,7}}|tama[nñ]o|diagonal|pantalla)[^\n]{{0,40}}\b{z}\s*(?:'|\"|”|pulg)", re.I)
        fin = re.compile(r"^\s*\d\d\.\d\d\.?\s+[A-ZÁÉÍÓÚÑ]{4}|(?:PANTALLA|EQUIPO)\w*\s+CANTIDAD\s*:|^\s*PANTALLA\s+LCD|^\s*[IÍ]TEM\s+\d", re.I)
        for i, l in enumerate(lineas):
            if not ancla.search(l[3]): continue
            k = next((j for j in range(i + 2, min(i + 130, len(lineas))) if fin.search(lineas[j][3])), min(i + 130, len(lineas)))
            x = {c: v for c, v in asdict(X.extraer(junto(i, k))).items() if v is not None}
            if len(x) > len(mejor): mejor, tramo = x, (i, k)
        mejor.pop("tamano_pulgadas", None)
    if not mejor:
        ini = {}; [ini.setdefault((l[0], l[1]), i) for i, l in enumerate(lineas)]
        for i in inter:
            a = ini[(pags[i][0], pags[i][1])]; u = min(i + 2, len(pags) - 1)
            b = next((q for q in range(a, len(lineas)) if (lineas[q][0], lineas[q][1]) not in {(pags[j][0], pags[j][1]) for j in range(i, u + 1)}), len(lineas))
            x = {c: v for c, v in asdict(X.extraer(junto(a, b))).items() if v is not None}
            if len(x) > len(mejor): mejor, tramo = x, (a, b)
        if pulgadas: mejor.pop("tamano_pulgadas", None)
    out = {}
    for c, v in mejor.items():
        num = re.search(r"\d+", str(v)); pat = re.compile(_CITA.get(c, c), re.I); L = [l for l in lineas[tramo[0]:tramo[1]] if pat.search(l[3])]
        l = next((l for l in L if num and num[0].lstrip("0") in re.sub(r"(?<=\d)[.,](?=\d{3})", "", l[3])), L[0] if L else None)
        if l is None: continue                                       # sin una frase que lo respalde no se afirma
        out[c] = {"valor": v, "pagina": l[1], "origen": l[2], "documento": l[0], "cita": re.sub(r"\s+", " ", l[3]).strip(" -•")[:170]}
    return out


def _json(ruta, vacio):
    return json.loads(Path(ruta).read_text(encoding="utf-8")) if Path(ruta).exists() else vacio


def declarado(campo, exigido):
    """Nota si Brighter declaró disponible lo exigido sin ficha que lo acredite. Lo marcado como posibilidad futura no cuenta."""
    n = lambda s: int((re.search(r"\d+", str(s)) or [0])[0])
    for d in _json(DECLARADO, {}).get("disponible", []):
        if d.get("campo") == campo and n(exigido) and n(d["valor"]) >= n(exigido):
            return f"Falta ficha del fabricante: Brighter declaró el {d['fecha']} que puede ofertar {d['valor']}, sin precisar modelo."
    return ""


def a_mano(b, nomenclatura, pulgadas):
    """({campo: exigencia}, desactualizadas): lo que una persona leyó en estas mismas bases. Si el archivo cambió, no se usa."""
    L = [x for x in _json(A_MANO, []) if x["nomenclatura"] == nomenclatura and x["pulgadas"] == pulgadas]; ok = [x for x in L if x["sha256"] == b.get("sha256")]
    return {x["campo"]: {"valor": x["valor"], "pagina": x["pagina"], "origen": "mano", "documento": b.get("titulo"), "cita": x["cita"]} for x in ok}, len(L) - len(ok)


def comparar(req):
    """(modelo BTOUCH, filas, medido): compara con el modelo del tamaño pedido o, si no existe, el inmediato superior."""
    import evaluar_licitacion as Ev, fichas
    BT = [f for f in fichas.TODAS if f.marca == "BTOUCH"]; pul = (req.get("tamano_pulgadas") or {}).get("valor")
    if not pul: return None, [], 0.0
    igual = [f for f in BT if f.tamano_pulgadas == pul]; mayor = sorted({f.tamano_pulgadas for f in BT if f.tamano_pulgadas > pul})
    cand = igual or [f for f in BT if mayor and f.tamano_pulgadas == mayor[0]] or [max(BT, key=lambda f: f.tamano_pulgadas)]
    vals = {k: d["valor"] for k, d in req.items()}
    res = sorted((Ev.Resumen(f, Ev.evaluar(vals, f)) for f in cand), key=lambda r: (r.cuenta[Ev.NO_CUMPLE], -r.cuenta[Ev.CUMPLE], bool(r.ficha.ops_disponible) != bool(vals.get("ops_requerido"))))
    r = res[0]; filas = []
    for v in r.veredictos:
        d = req[v.campo]; e = {Ev.CUMPLE: SI, Ev.NO_CUMPLE: NO}.get(v.resultado, PC); nota = v.nota
        if v.campo == "tamano_pulgadas" and e == NO and r.ficha.tamano_pulgadas > pul: e, nota = PC, "BTOUCH ofrece el tamaño superior; confirmar que las bases digan «como mínimo»."
        if v.campo == "contraste" and e == NO and re.search(r"din", d["cita"], re.I): e, nota = PC, "Piden contraste dinámico y la ficha BTOUCH solo declara el estático: pedirlo al fabricante."
        dec = declarado(v.campo, v.exigido) if e == NO else ""
        if dec: e, nota = PC, dec
        if d["origen"] == "ocr" and e != PC: nota = f"Leído por OCR (parece: {e.lower()}). {nota}".strip(); e = PC
        filas.append({"exigencia": v.etiqueta, "pide": f"{v.exigido:g}" if isinstance(v.exigido, float) else re.sub(r"^(\d+)\.0$", r"\1", str(v.exigido)), "btouch": str(v.ofrecido), "resultado": e, "nota": nota, "cita": d["cita"], "pagina": d["pagina"], "documento": d["documento"], "origen": d["origen"], "falta_ficha": bool(dec)})
    return f"{r.ficha.marca} {r.ficha.modelo}", filas, r.medido


def sugerir(f, ahora):
    """Número de regla. Se aplica la primera que corresponda."""
    if f["cierre"] and f["cierre"] < ahora: return "1"
    if not f["bases_ok"]: return "2"
    if not f["pide_interactiva"]:
        if f["otros"]: return "4"
        if f["mencion"]: return "5"
        return "3" if not f["ilegibles"] else "2"
    if any(x["resultado"] == NO for x in f["btouch"]): return "6" if f["fin_consultas"] and f["fin_consultas"] >= ahora else "7"
    if not f["pulgadas"] or f["medido"] < .6 or any(x["origen"] == "ocr" or x.get("falta_ficha") for x in f["btouch"]): return "8"
    if not f["ofertas"] or (f["ofertas"].date() - ahora.date()).days < 5: return "9"
    return "10"


def _etapa(ficha, palabra):
    for c in ficha.get("listaCronograma") or []:
        if palabra in V.norm(c["nombreEtapa"]): return fecha(f"{c['fechaInicio']} {c.get('horaInicio') or ''}"), fecha(f"{c['fechaFin']} {c.get('horaFin') or '23:59'}")
    return None, None


def analizar(d, ahora=None, ficha=None, bajar=None):
    """Una licitación completa. Lo que no se pudo saber queda en None y se explica en `avisos`."""
    import ficha_seace as F
    ahora = ahora or dt.datetime.now(); av = []
    f = {"id": str(d["id"]), "nomenclatura": d["nomenclatura"], "entidad": d["entidad"], "objeto": d["descripcion"], "clave": d.get("clave"), "enlace": d["enlace"], "cierre": fecha(d["fecha_fin_inscripcion"]),
         "ofertas": fecha(d["fecha_presentacion"]), "fin_consultas": None, "lugar": None, "items": [], "bases_ok": False, "pide_interactiva": None, "otros": [], "ilegibles": 0, "pulgadas": None, "cantidad": None,
         "btouch": [], "modelo": None, "medido": 0.0, "paginas": 0, "por_ocr": 0, "mencion": None, "pantallas": [], "contraste": "Sin contrastar", "valor": d.get("valor_referencial"), "bases": None}
    try: x = ficha or F.obtener_ficha(f["id"], cache_dir=CACHE / "fichas", forzar=True)
    except Exception as e:                                           # noqa: BLE001
        av.append(f"El SEACE no respondió la ficha ({type(e).__name__}); los datos vienen solo de la lista."); x = None
    if x:
        _, c1 = _etapa(x, "registro de participantes"); o0, _ = _etapa(x, "presentacion de"); _, q1 = _etapa(x, "formulacion de consultas")
        dif = [n for n, a, b in (("nomenclatura", x.get("nomenclatura"), f["nomenclatura"]), ("cierre", c1 and c1.date(), f["cierre"] and f["cierre"].date()),
                                 ("presentación de ofertas", o0 and o0.date(), f["ofertas"] and f["ofertas"].date())) if a and a != b]
        f["contraste"] = "Coincide con la ficha" if not dif else "La lista y la ficha difieren en: " + ", ".join(dif) + " (se usa la ficha)"
        f["objeto"] = x.get("descripcionObjeto") or f["objeto"]
        f["cierre"], f["ofertas"], f["fin_consultas"] = c1 or f["cierre"], o0 or f["ofertas"], q1
        its = x.get("listaItems") or []; f["items"] = [(i.get("descripcion"), i.get("cantidad"), i.get("unidadMedia")) for i in its]
        f["lugar"] = " / ".join(sorted({str(i[k]).title() for i in its for k in ("departamento",) if i.get(k)})) or None
        try: b = leer_bases(F.documentos(x), f["id"], bajar)
        except Exception as e: b = {"ok": False, "motivo": f"{type(e).__name__}: {e}", "paginas": []}   # noqa: BLE001
        f["bases_ok"] = b["ok"]
        if not b["ok"]: av.append("Bases: " + b["motivo"] + ".")
        else:
            p = b["paginas"]; f["bases"] = f"{b['tipo']}: {b['titulo']}"; f["paginas"] = len(p); f["por_ocr"] = sum(q[3] == "ocr" for q in p); f["ilegibles"] = sum(q[3] == "ilegible" for q in p)
            i0, _ = _etapa(x, "integracion de las bases")
            if i0 and i0 <= ahora and "integradas" not in V.norm(b["tipo"]): av.append(f"El cronograma dice que las bases se integraron el {i0:%d/%m/%Y}, pero la ficha solo publica las administrativas: lo leído pudo cambiar. Vuelva a mirar la ficha.")
            if f["ilegibles"]: av.append(f"{f['ilegibles']} página(s) escaneadas no se pudieron leer (pueden estar en blanco).")
            inter, otros = buscar_pantallas(p); f["pide_interactiva"] = bool(inter); f["otros"] = sorted({(a, n, o) for a, n, o in otros}, key=lambda q: (q[1] or 0))
            if inter:
                i = inter[0]; f["mencion"] = {"pagina": p[i][1], "origen": p[i][3], "cita": cita(p[i][2], r"interactiv|t[aá]ctil")}
                cu = cuadro(p); r = exigencias(p, inter)
                # nombrarlas (p. ej. como experiencia del postor) no es pedirlas: debe haber especificaciones
                f["pide_interactiva"] = bool(cu) or "tamano_pulgadas" in r or len(r) >= 4
            if f["pide_interactiva"]:
                if not cu and "tamano_pulgadas" in r: cu = [(None, r["tamano_pulgadas"]["valor"], r["tamano_pulgadas"]["pagina"], r["tamano_pulgadas"]["origen"], r["tamano_pulgadas"]["cita"])]
                f["pantallas"] = cu; f["pulgadas"] = max((q[1] for q in cu), default=None); f["cantidad"] = sum(q[0] or 0 for q in cu) or None
                med = []
                for q, z, pag, orig, lit in cu:
                    rz = exigencias(p, inter, z); rz["tamano_pulgadas"] = {"valor": float(z), "pagina": pag, "origen": orig, "documento": p[inter[0]][0], "cita": lit}
                    man, viejas = a_mano(b, f["nomenclatura"], z); rz.update(man)
                    if viejas: av.append(f"Hay {viejas} dato(s) leídos a mano en una versión anterior de las bases: no se usaron, hay que volver a leer.")
                    mod, fil, m = comparar(rz); med.append(m); f["btouch"] += [{**w, "modelo": mod, "pulgadas": z} for w in fil]
                f["modelo"] = " y ".join(dict.fromkeys(w["modelo"] for w in f["btouch"] if w["modelo"])) or None; f["medido"] = min(med, default=0.0)
                una = [q for q in f["items"] if _INTER.search(V.norm(q[0]))]
                if not f["cantidad"] and len(una) == 1 and float(una[0][1] or 0) > 1: f["cantidad"] = una[0][1]
                esc = sorted({w["pagina"] for w in f["btouch"] if w["origen"] == "ocr"})
                if esc: av.append(f"Las especificaciones están en páginas escaneadas ({', '.join(map(str, esc))} del PDF). El programa reconoció {sum(w['origen'] == 'ocr' for w in f['btouch'])} exigencias y puede haber más: léalas completas.")
                if not f["cantidad"]: av.append("Cantidad de pantallas: no se encontró escrita de forma clara; ver las bases.")
                if not f["pulgadas"]: av.append("No se encontró el tamaño en pulgadas de forma clara.")
    f["regla"] = sugerir(f, ahora); f["sugerencia"] = next(s for n, s, _ in REGLAS if n == f["regla"]); f["motivo"] = MOTIVO[f["regla"]]; f["avisos"] = av
    return f


#: Compras de equipos cuyo título no nombra pantallas pero que suelen llevarlas (aulas, auditorios): también se leen sus bases.
_SUELEN = re.compile(r"\b(aulas?|auditorios?|multimedia|innovacion pedagogica|(?:equipamiento|acondicionamiento|equipos?) tecnologic\w*|salas? de (?:reunion|conferencia|simulacion|computo)\w*)\b")
_AJENO = re.compile(r"\b(switch|red principal|seguridad|laboratorio|blusas?|camisas?|mobiliario escolar)\b")


def limpiar_docs(dias=45):
    """Borra los archivos de bases que este programa bajó hace más de `dias`; el texto leído se conserva."""
    import shutil
    for d in (CACHE / "docs").glob("*"):
        if d.is_dir() and time.time() - d.stat().st_mtime > dias * 86400: shutil.rmtree(d, ignore_errors=True)


def analizar_todas(db=DB, ahora=None):
    rub, pos = candidatas(db, ahora); out = []
    lee = [d for d in pos if _SUELEN.search(V.norm(d["descripcion"] + " " + (d.get("texto_items") or ""))) and not _AJENO.search(V.norm(d["descripcion"]))]
    pos = [d for d in pos if d not in lee]; rub = rub + [{**d, "clave": "(equipos en general: se abrieron las bases para ver)"} for d in lee]
    for i, d in enumerate(rub[:MAX_FICHAS]):
        if i: time.sleep(PAUSA)
        out.append(analizar(d, ahora)); print(f"  {d['nomenclatura']}: {out[-1]['sugerencia']} (regla {out[-1]['regla']})", flush=True)
    return out, pos, max(0, len(rub) - MAX_FICHAS)


if __name__ == "__main__":
    a, p, n = analizar_todas(); print(json.dumps(a, ensure_ascii=False, indent=1, default=str)[:4000]); print(len(p), "posibles"); [print(" ", x["nomenclatura"], x["entidad"][:40], "|", x["descripcion"][:110]) for x in p]
