"""Filas finales: procesos únicos + participaciones. Todo sale de la base oficial o de actas del SEACE."""
import re, collections, unicodedata, sqlite3
try:
    from . import datos as D, segmento as S, precios as U
except ImportError:
    import datos as D, segmento as S, precios as U
RB=D.RB; SUR={"AREQUIPA","MOQUEGUA","TACNA","PUNO","CUSCO","APURIMAC","MADRE DE DIOS"}
FUERA={"1047191":("LIMA","LIMA"),"1037421":("LIMA","LIMA"),"952125":("PIURA","TALARA"),"1218109":("LIMA","LIMA"),"1267865":("ANCASH","CASMA"),"1272334":("ANCASH","CASMA")}
def N(s): return re.sub(r"[^A-Z0-9]+"," ",unicodedata.normalize("NFD",s.upper()).encode("ascii","ignore").decode()).strip()
def corto(s):
    s=re.sub(r"\s+"," ",s).strip()
    s=re.sub(r"\s*-\s*[A-Z &]+S\.A\.C\.?$","",s) if len(s)>45 else s
    for a,b in (("SOCIEDAD ANONIMA CERRADA","S.A.C."),("EMPRESA INDIVIDUAL DE RESPONSABILIDAD LIMITADA","E.I.R.L."),("SOCIEDAD COMERCIAL DE RESPONSABILIDAD LIMITADA","S.R.L.")): s=s.replace(a,b)
    return s
def tipo_entidad(e):
    n=N(e)
    if "UNIVERSIDAD" in n: return "Universidad"
    if "MUNICIPALIDAD" in n: return "Municipalidad"
    if "GOBIERNO REGIONAL" in n or "GOB REG" in n: return "Gobierno regional"
    return "Entidad nacional"
def proc(n):
    p=n.split("-")[0]+"-"+n.split("-")[1]
    return {"LP-SM":"Licitación pública","LP-ABR":"Licitación pública abreviada","AS-SM":"Adjudicación simplificada","COMPRE-SM":"Comparación de precios","COMPRE-COMPRE":"Comparación de precios","DIRECTA-DIRECTA":"Contratación directa","CONV-PROC":"Régimen de convenio / organismo"}.get(p,p)
def estado(sd,monto):
    if monto: return "Adjudicado"
    s=set(sd)
    if "CONVOCADO" in s: return "En curso"
    if "DESIERTO" in s: return "Desierto"
    return "Cancelado / nulo"
def construir():
    X,DB,V,c=D.cargar(); O=D.ofertas()
    g=collections.OrderedDict()
    for k in S.PRINCIPAL+S.MIXTO:
        x=X[k]; g.setdefault((x["tender"]["title"],x["buyer"]["name"]),[]).append(k)
    PR=[];PA=[]
    for (nom,ent),ks in g.items():
        k=max(ks,key=lambda q:(bool(V.get(q)),X[q].get("date","")))
        x=X[k];t=x["tender"];d=DB.get(k)
        cur={a["value"]["currency"] for a in x.get("awards",[])}; assert cur<={"PEN"},(k,cur)
        if d: monto=sum(r["monto"] or 0 for r in V.get(k,[])); dep,prov=d["departamento"],d["provincia"]; fecha=d["fecha_convocatoria"]; url=d["url_origen"]
        else:
            monto=sum(a["value"]["amount"] for a in x.get("awards",[])); dep,prov=FUERA[k]; fecha=t["tenderPeriod"]["startDate"][:10]; url="https://contratacionesabiertas.oece.gob.pe/proceso/"+x["ocid"]
        url="https://contratacionesabiertas.oece.gob.pe/proceso/"+x["ocid"]
        # ganadores vigentes
        if d: G=[tuple(r) for r in c.execute("select distinct g.proveedor_id,g.tipo_id,g.nombre from adjudicacion_ganadores g join adjudicacion_items i using(ocid,adjudicacion_id) where g.ocid=? and i.situacion='vigente'",(x["ocid"],))]
        else: G=[(re.sub(r"\D","",s["id"]),"RUC",s["name"]) for a in x.get("awards",[]) for s in a["suppliers"]]
        MG={}
        if d:
            for r in c.execute("select g.proveedor_id,sum(i.monto) from adjudicacion_ganadores g join adjudicacion_items i using(ocid,adjudicacion_id) where g.ocid=? and i.situacion='vigente' group by 1",(x["ocid"],)): MG[r[0]]=r[1]
        else:
            for q in G: MG[q[0]]=monto
        tx=t["description"]+" # "+" # ".join(i.get("description")or"" for i in t["items"])
        pul=re.findall(r"\b(65|75|82|85|86|98|100|105|110)\s*(?:\"|''|”|¨|¿|in\b|IN\b|PULG)",tx)
        pul=sorted(set(pul)); pul=int(pul[0]) if len(pul)==1 else None
        if not pul and re.search(r"INTERACTIVAS DE 86 PARA",tx): pul=86
        q=sum(i["quantity"] for i in t["items"]); obs=[]
        if k in S.MIXTO: q=None; obs.append("Paquete con otros bienes: el monto no es solo de pantallas.")
        elif q==1 and monto>30000: q=None; obs.append("La fuente publica cantidad 1 (global); las pantallas salen del contrato o las bases." if nom in U.PRECIO and U.PRECIO[nom][0] else "La fuente publica cantidad 1 (global): unidades no publicadas.")
        if k=="1273768": q=15
        if k in ("2023-753-101","2023-854-25","954444"): obs.append("No es un panel: pizarra táctil que usa proyector o PC.")
        if k=="2024-214-165": obs.append("Es un panel LED de exterior sobre poste, no una pantalla de aula.")
        if k=="1242792": obs.append("La fuente publica 178 unidades: son 79 pantallas de 98\" y 99 UPS.")
        if k in S.PRINCIPAL and nom in U.PRECIO: q=U.PANTALLAS.get(nom,U.PRECIO[nom][0]); pul=None if nom in U.PANTALLAS else U.PRECIO[nom][1]
        res="Sí" if any("resoluci" in (z.get("title")or"") for r in x.get("contracts",[]) for z in r.get("documents",[])) else ""
        if res: obs.append("SEACE publica una resolución del contrato"+(" (26/06/2025) y su nulidad (03/07/2026); hay arbitraje." if k=="2024-421-83" else " (carta de resolución del contrato 08/2025)."))
        if len(ks)>1: obs.append(f"{len(ks)} registros en la fuente para la misma convocatoria; se cuenta una vez.")
        if k=="1047191" or not d: obs.append("Recuperado por catálogo CUBSO; no estaba en el historial filtrado.")
        # ofertas
        o=None;src=""
        if nom in D.ACTAS: o,src=D.ACTAS[nom]
        else:
            L=O.get(nom)
            if not L and O.get("clave:"+k): L=O["clave:"+k]; obs.append("El reporte de ofertas del SEACE lleva el código de la convocatoria previa.")
            for a,v,s in L or []:
                if v and monto: continue   # el reporte dice «sin propuestas» pero hubo adjudicación: no es la versión final
                if o is None or len(a)>len(o): o,src=a,s
        if nom.startswith("AS-SM-1-2024-GR-DRE"): obs.append("Hubo hasta tres llamados bajo este código.")
        T={}
        reg=max(ks,key=lambda q:(q==k and len(X[q]["tender"].get("tenderers",[]))>0,len(X[q]["tender"].get("tenderers",[]))))
        ocultos=0
        if d:
            for r in c.execute("select proveedor_id,tipo_id,nombre from postores where ocid=?",(X[reg]["ocid"],)):
                if r[1]=="OCULTO_POR_LA_FUENTE": ocultos+=1
                elif r[1]!="CODIGO_INTERNO_SEACE": T[r[0]]=[r[2],"Sí"]
        else:
            for s in t.get("tenderers",[]):
                T[re.sub(r"\D","",s["id"])]=[s["name"],"Sí"]
        id_=len(PR)+1; gan=[]
        of={};CO=[]   # ofertas individuales; consorcios que ofertaron: (código, nombre, líder, integrantes o None)
        for a,n in (o or []):
            nn=N(n)
            if "CONSORCIO" in nn and "ALPHA" not in nn: CO.append([a+"-C",n.upper().strip(),a,next((m for (p,s),m in D.CONSORCIOS.items() if p==nom and s in nn),None)])
            else: of[a]=n
        for a,n in of.items():
            if a not in T: T[a]=[n,"Sí"]
        W={}
        for gid,tp,gn in G:
            m=MG.get(gid,0); c1=next((q for q in CO if N(q[1])==N(gn)),None)
            if c1 is None and "CONSORCIO" in gn and "ALPHA" not in gn: c1=["x",gn,None,next((m2 for (p,s),m2 in D.CONSORCIOS.items() if p==nom and s in N(gn)),None)]; CO.append(c1)
            if c1: c1[0]=gid; key=gid
            else:
                key=gid if gid in T else next((a for a,n in of.items() if N(n)==N(gn)),None) or next((a for a,v in T.items() if N(v[0])==N(gn)),None)
                if key is None: key=gid; T[key]=[gn,"No"]
            W[key]=m; gan.append((key,gn,m))
        dentro={}   # RUC del integrante -> consorcio
        for cod,n,lider,I in CO:
            T[cod]=[n,"No (consorcio)"]; of[cod]=n
            for a,e in (I or ([(lider,None)] if lider else [])):
                if a not in T: T[a]=[e or "(líder de "+n+")","No (vía consorcio)"]
                dentro[a]=(cod,n)
        nb=next((c for a,(c,_) in dentro.items() if a==RB),None); bo=RB in of
        for a,(n,r) in T.items():
            cod,cn=dentro.get(a,(None,"")); m=W.get(a,0); solo=a in of or a in W
            PA.append(dict(id=id_,ruc=a,emp=corto(n),reg=r,of=("Sí" if solo else "En consorcio" if cod else "No") if o is not None else "En consorcio" if cod else "Sin dato",
              gano="Sí" if a in W else "En consorcio" if cod in W else "No",monto=m,src=src,cons=cn if cod else "",mcons=W.get(cod,0) if cod else 0,
              rel="Brighter" if a==RB else "Socio" if nb and (cod==nb or a==nb) else ""))
        integ={n:I for _,n,_,I in CO}
        PR.append(dict(id=id_,key=k,fecha=str(fecha or "")[:10] or None,anio=int((str(fecha) if fecha else nom.split("-")[3])[:4]),nom=nom,ent=ent,dep=dep,prov=prov,zona="Sur" if dep in SUR else "Resto",tent=tipo_entidad(ent),proc=proc(nom),seg="Mixto" if k in S.MIXTO else "Principal",obj=re.sub(r"\s+"," ",t["description"].replace("¿",'"')).strip()[:300],est=estado([i["statusDetails"] for i in t["items"]],monto),monto=monto,integ="; ".join(n+": "+(" + ".join(e for _,e in I) if I else "integrantes no publicados en lo leído") for n,I in integ.items()),clase=U.PRECIO.get(nom,[None]*4)[3] if k in S.PRINCIPAL else None,incl=U.PRECIO.get(nom,[None]*5)[4] if k in S.PRINCIPAL else None,marca=U.PRECIO.get(nom,[None]*6)[5] if k in S.PRINCIPAL else None,gan=" / ".join(corto(b) for _,b,_ in gan),rgan=" / ".join(a for a,_,_ in gan),q=q,pul=pul,ocultos=ocultos,ofk=o is not None,res=res,url=url,obs=" ".join(obs),ocid=x["ocid"],conf=(d or {}).get("confianza_rubro","")))
    orden=sorted(PR,key=lambda p:(p["seg"]!="Principal",p["fecha"] or "",p["nom"])); m={p["id"]:i+1 for i,p in enumerate(orden)}
    for p in orden: p["id"]=m[p["id"]]
    for a in PA: a["id"]=m[a["id"]]
    PA.sort(key=lambda a:(a["id"],a["of"]!="Sí",a["emp"]))
    # Audiovisual relacionado: una fila por nomenclatura+entidad
    usados={p["ocid"] for p in PR}|{X[k]["ocid"] for k in S.PRINCIPAL+S.MIXTO}
    mv=collections.defaultdict(dict)
    for r in c.execute("select ocid,moneda,sum(monto) from adjudicado_vigente group by 1,2"): mv[r[0]][r[1]]=r[2]
    av={}
    for r in c.execute("select * from procesos where categoria_rubro not in ('INSTRUMENTO')"):
        if r["ocid"] in usados: continue
        cat=r["categoria_rubro"]; key=r["ocid"].split("seacev3-")[1]
        if cat=="INTERACTIVA": cat="EXCLUIDO DE INTERACTIVA"
        a=dict(anio=int(str(r["fecha_convocatoria"])[:4]) if r["fecha_convocatoria"] else r["anio_nomenclatura"],fecha=r["fecha_convocatoria"],cat=cat,nom=r["nomenclatura"],ent=r["entidad"],dep=r["departamento"],conf=r["confianza_rubro"],pen=mv[r["ocid"]].get("PEN",0),usd=mv[r["ocid"]].get("USD",0),url="https://contratacionesabiertas.oece.gob.pe/proceso/"+r["ocid"],obj=r["objeto"],act=str(r["fecha_actualizacion"]))
        q=(r["nomenclatura"],r["entidad"])
        if q not in av or (a["pen"]+a["usd"]>0,a["act"])>(av[q]["pen"]+av[q]["usd"]>0,av[q]["act"]): av[q]=a
    AV=sorted(av.values(),key=lambda a:(a["anio"],a["cat"],a["nom"]))
    PF={}
    a=sqlite3.connect(f"file:{D.R/'data/analisis.db'}?mode=ro",uri=True)
    for r in a.execute("select ruc,ciudad,marcas,tipo_relacion from perfiles_empresas"): PF[r[0]]=r[1:]
    return orden,PA,AV,PF
if __name__=="__main__":
    import statistics as st
    P,A,AV,PF=construir(); M=[p for p in P if p["seg"]=="Principal"]
    T=sum(p["monto"] for p in M); print(len(M),len(P)-len(M),T,sum(p["ofk"] for p in M),len(A),len(AV),{p["conf"] for p in P},{p["proc"] for p in P},{(p["tent"],p["ent"]) for p in P if p["tent"]=="Entidad nacional"})
    for y in range(2023,2027):
        q=[p for p in M if p["anio"]==y]; print(y,len(q),collections.Counter(p["est"] for p in q),sum(p["monto"] for p in q),st.median([p["monto"] for p in q if p["monto"]]))
    ids={p["id"]:p for p in M}; B=[a for a in A if a["ruc"]==RB]; print([(a["id"],ids[a["id"]]["nom"],a["of"],a["gano"]) for a in B])
    w=collections.Counter();n=collections.Counter()
    for a in A:
        if a["id"] in ids and a["gano"]=="Sí": w[(a["emp"])]+=a["monto"]; n[a["emp"]]+=1
    for e,m in w.most_common(14): print(e,m,n[e],round(m/T*100,1))
    print("suma ganadores",sum(w.values()),"HHI",sum((v/T*100)**2 for v in w.values()))
    print(collections.Counter(p["dep"] for p in M).most_common(), collections.Counter(p["zona"] for p in M), sum(p["monto"] for p in M if p["zona"]=="Sur"))
    r=collections.Counter(a["emp"] for a in A if a["id"] in ids and a["reg"]=="Sí"); print(r.most_common(20)); print(len({a["ruc"] for a in A if a["id"] in ids}))
    bi={a["id"] for a in B}; print(collections.Counter(a["emp"] for a in A if a["id"] in bi and a["ruc"]!=RB).most_common(14))
    print([ (p["nom"],p["ocultos"]) for p in P if p["ocultos"]])
    print([(p["pul"],p["anio"],p["q"],round(p["monto"]/p["q"])) for p in M if p["q"] and p["monto"]])
