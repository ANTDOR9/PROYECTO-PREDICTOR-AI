"""Arma los datos del estudio: una fila por convocatoria única, participantes registrados y ofertas presentadas."""
import pickle, re, io, zipfile, pathlib, sqlite3, collections
import pdfplumber
try: from . import segmento as S
except ImportError: import segmento as S
R=pathlib.Path(__file__).resolve().parents[2]; H=R/"data/historial_oficial"
VIEJO=pathlib.Path(r"C:\Users\Diseño\Downloads\ESTUDIO MERCADO-20261223T145310Z-1-001\ESTUDIO MERCADO\LISTA DE LICITACIONES ESTUDIADAS")
RB="20434852375"
def ruc(s): return re.sub(r"^PE-RUC-","",s or "")
def _rep(b):
    with pdfplumber.open(io.BytesIO(b)) as p: t="\n".join((q.extract_text() or "") for q in p.pages)
    n=re.search(r"Nomenclatura : (\S.*)",t); n=n[1].strip() if n else None
    d=[]
    for a,nm in re.findall(r"^(\d{11})\s+(.+?)\s+\d\d/\d\d/\d{4}\s+\d\d:",t,re.M):
        if a not in [x[0] for x in d]: d.append((a,nm.strip()))
    return n,d,"No se presentaron" in t
def ofertas():
    """nomenclatura -> (lista de (ruc,nombre), fuente)"""
    o={}
    for f in sorted((H/"documentos_seace").glob("*_prop*.zip")):
        z=zipfile.ZipFile(f)
        for i in z.namelist():
            if i.lower().endswith(".pdf"):
                n,d,v=_rep(z.read(i)); o.setdefault(n,[]).append((d,v,"SEACE: "+f.name))
    for f in sorted((H/"documentos_seace/actas_61").glob("*_prop*.bin")):
        b=f.read_bytes()
        if b[:2]==b"PK": z=zipfile.ZipFile(io.BytesIO(b)); B=[z.read(i) for i in z.namelist() if i.lower().endswith(".pdf")]
        else: B=[b] if b[:4]==b"%PDF" else []
        for q in B:
            n,d,v=_rep(q)
            for z in (n,"clave:"+f.name.split("_")[0]): o.setdefault(z,[]).append((d,v,"SEACE: "+f.name))
    for f in sorted(VIEJO.glob("*/0Reporte*.pdf")):
        n,d,v=_rep(f.read_bytes()); o.setdefault(n,[]).append((d,v,"SEACE (PDF de la carpeta antigua): "+f.parent.name))
    return o
# Leídas en actas escaneadas o de texto del SEACE
ACTAS={"LP-ABR-3-2025-MPC-1":([("20605551590","PROTECNOLOGIA E.I.R.L."),("20454043660","GRUPO UPGRADE S.A.C."),("20613520369","INFRAESTRUCTURA DIGITAL ANDINA S.A.C."),("20605002880","MACE GROUP S.R.L.")],"SEACE: acta de evaluación 11/12/2025"),
"AS-SM-62-2023-UNSA-1":([("20605361901","INVERSIONES MARHIL S.R.L."),("20454043660","GRUPO UPGRADE S.A.C."),("20369236874","STANDAR S.R.L."),("20518446372","TECNOLOGIA Y CREATIVIDAD S.A.C."),("20605832424","D´LEON IMPLEMENT E.I.R.L."),("20565583493","CAMPO SONORO DEL PERU S.A.C."),(RB,"BRIGHTER (PERU) S.A.C."),("20498152555","CONSORCIO CSC-MYL"),("20454836066","PERUANA DE INFORMATICA SOCIEDAD ANONIMA CERRADA"),("20607798860","SIDESYS S.A."),("20610357424","URSA INNOVA S.A.C.")],"SEACE: acta de evaluación 05/03/2024"),
"AS-SM-148-2024-GRJ-CS-1":([("20608457101","CUY TECHNOLOGIES E.I.R.L."),("20603786301","MUR TECNOLOGIA S.A.C."),("20486243164","WARE HOUSE PC E.I.R.L."),("20606082119","CORPORACION PIRKA S.A.C."),("20518446372","TECNOLOGIA Y CREATIVIDAD S.A.C.")],"SEACE: acta de otorgamiento o desierto"),
"AS-SM-42-2024-OEC/GR-PUNO-1":([("20369236874","STANDAR S.R.L."),("20602883931","GRUPO VIZEL"),("20498152555","COMPUTER SHOP'S"),("20454836066","PERUANA DE INFORMATICA SOCIEDAD ANONIMA CERRADA"),("20448877621","DISTRIBUCIONES INNTELSAC"),("20602919642","FUSION CERTIFICACION"),("20419669394","TELVICOM"),("20602517684","AS INFORMATIC"),("10429190849","ALMEIDA ROBLES PAULO CESAR"),("20610360603","SUMINISTROS AR"),("20601803861","TOQEN"),("10703730359","PANCA TURPO MIRIAM MADELEIN"),("10239748339","FLORES VARGAS GIM DARWIN")],"SEACE: acta de evaluación")}
# Consorcios: (nomenclatura, trozo del nombre) -> integrantes (RUC, nombre). Fuente: reporte o acta de buena pro, contrato o promesa de consorcio.
NRC=("20601239290","NRC CORPORACIONES E.I.R.L."); NYB=("20606810769","N & B SOLUCIONES ONLINE S.A.C."); JAV=("20613953079","CONSULTORES INGENIERIA Y LOGISTICA JAVIYES S.A.C."); PDI=("20454836066","PERUANA DE INFORMATICA S.A.C."); BRI=(RB,"BRIGHTER (PERU) S.A.C.")
CONSORCIOS={
("LP-SM-7-2023-MDP/CS-1-1","RED DINAMICA"):[("s/RUC RED DINAMICA","RED DINAMICA S.A.C."),("20469317855","PC LINK S.A.C.")],
("LP-SM-3-2023-MDL/CS-1","SME"):[("20563502178","GRUPO DE DESARROLLO TELECOMUNICACIONES S.A.C."),("20600384849","SERVICIOS Y MATERIALES ELECTRICOS E.I.R.L.")],
("LP-SM-1-2025-UNAJ/CS-1","INTERACTIVO DIGITAL"):[NYB,NRC],
("AS-SM-12-2025-UNAJ/CS-1","PANTALLAS JULIACA"):[PDI,BRI],
("AS-SM-12-2025-UNAJ/CS-1","EDUCATIVO TECNOLOGICO"):[NRC,NYB],
("AS-SM-12-2025-UNAJ/CS-1","CONSORCIO JULIACA"):[("20614329417","DOMINUS INFRAESTRUCTURA S.A.C."),("20603786301","MUR TECNOLOGIA S.A.C."),("s/RUC MEGATRON","CONSTRUCTORA E INMOBILIARIA MEGATRON E.I.R.L.")],
("AS-SM-12-2025-UNAJ/CS-2","TRANSFORMACION TECNOLOGICA"):[BRI,PDI],
("AS-SM-12-2025-UNAJ/CS-2","INNOVACION TECNOLOGICA"):[NRC,("20448094783","LAPTOP PLAZA & CIA S.A.C.")],
("LP-SM-1-2026-UNAJ/C-1","INNOVACION TECNOLOGICA"):[NRC,NYB,JAV],
("LP-ABR-6-2026-MDCH-OC-1","INNOVACION TECNOLOGICA"):[NRC,JAV],
("LP-SM-1-2026-CS-MDS-1","INNOVACION TECNOLOGICA"):[NRC,NYB,JAV],
("LP-SM-27-2026-COMITE-MDM-1","NABELY"):[("20610750517","INVERSIONES GENERALES FERSAC E.I.R.L."),("20602754104","GRUPO TASPAC E.I.R.L.")]}
def cargar():
    L=pickle.load(open(H/"estudio_registros.pkl","rb")); X={x["ocid"].split("seacev3-")[1]:x for x in L}
    c=sqlite3.connect(f"file:{H/'historial.db'}?mode=ro",uri=True); c.row_factory=sqlite3.Row
    DB={r["ocid"].split("seacev3-")[1]:dict(r) for r in c.execute("select * from procesos")}
    V=collections.defaultdict(list)
    for r in c.execute("select * from adjudicado_vigente"): V[r["ocid"].split("seacev3-")[1]].append(dict(r))
    return X,DB,V,c
if __name__=="__main__":
    X,DB,V,c=cargar(); O=ofertas()
    print([r[1] for r in c.execute("pragma table_info(adjudicado_vigente)")]); print(c.execute("select sql from sqlite_master where name='adjudicado_vigente'").fetchone()[0][:900])
    g=collections.defaultdict(list)
    for k in S.PRINCIPAL+S.MIXTO: x=X[k]; g[(x["tender"]["title"],x["buyer"]["name"])].append(k)
    for (n,e),ks in g.items():
        for k in ks:
            x=X[k]; d=DB.get(k); v=V.get(k,[])
            print(("M " if k in S.MIXTO else "P "),"*" if len(ks)>1 else " ",k,n,"|",d and (d["departamento"],d["provincia"],d["confianza_rubro"],d["categoria_rubro"],d["n_postores"],d["n_postores_ocultos"]),(x["tender"].get("tenderPeriod")or{}).get("startDate","")[:10],x.get("date","")[:10],"|",[i["statusDetails"] for i in x["tender"]["items"]],"| vig",sum(r.get("monto") or 0 for r in v),"raw",[a["value"]["amount"] for a in x.get("awards",[])],"| of",[(len(o[0]),o[1]) for o in O.get(n,[])], "RESOL" if any("resoluci" in (q.get("title")or"") for t in x.get("contracts",[]) for q in t.get("documents",[])) else "")
