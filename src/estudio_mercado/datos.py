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
    for f in sorted(VIEJO.glob("*/0Reporte*.pdf")):
        n,d,v=_rep(f.read_bytes()); o.setdefault(n,[]).append((d,v,"SEACE (PDF de la carpeta antigua): "+f.parent.name))
    return o
# Leídas en actas escaneadas o de texto del SEACE
ACTAS={"LP-ABR-3-2025-MPC-1":([("20605551590","PROTECNOLOGIA E.I.R.L."),("20454043660","GRUPO UPGRADE S.A.C."),("20613520369","INFRAESTRUCTURA DIGITAL ANDINA S.A.C."),("20605002880","MACE GROUP S.R.L.")],"SEACE: acta de evaluación 11/12/2025"),
"AS-SM-62-2023-UNSA-1":([("20605361901","INVERSIONES MARHIL S.R.L."),("20454043660","GRUPO UPGRADE S.A.C."),("20369236874","STANDAR S.R.L."),("20518446372","TECNOLOGIA Y CREATIVIDAD S.A.C."),("20605832424","D´LEON IMPLEMENT E.I.R.L."),("20565583493","CAMPO SONORO DEL PERU S.A.C."),(RB,"BRIGHTER (PERU) S.A.C."),("20498152555","CONSORCIO CSC-MYL"),("20454836066","PERUANA DE INFORMATICA SOCIEDAD ANONIMA CERRADA"),("20607798860","SIDESYS S.A."),("20610357424","URSA INNOVA S.A.C.")],"SEACE: acta de evaluación 05/03/2024")}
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
