"""Palabras de búsqueda del rubro. Un solo criterio para todas las fuentes. Los textos llegan ya normalizados.

- Se exigen TODOS los términos, también los cortos: antes «smart tv» aceptaba cualquier texto con «smart»
  y «pantalla led» cualquiera con «pantalla».
- Las exclusiones se comparan por palabra completa: antes «presa» descartaba todo lo que dijera «empresa»
  y «estand» lo que dijera «estándar».
"""
import json
import re
from functools import lru_cache
from pathlib import Path

VACIAS = {"de", "del", "la", "las", "el", "los", "y", "e", "para", "con", "en"}


def terminos(clave):
    return [t for t in clave.split() if t not in VACIAS]


@lru_cache(maxsize=4096)
def _palabra(t):
    return re.compile(rf"\b{re.escape(t)}(?:es|s)?\b")


def excluido(texto, excluir):
    return any(_palabra(x).search(texto) for x in excluir)


def coincide(texto, claves, excluir=()):
    """Primera clave cuyos términos están todos en `texto`, o None."""
    if excluido(texto, excluir): return None
    for c in claves:
        ts = terminos(c)
        if ts and all(_palabra(t).search(texto) for t in ts): return c
    return None


LEIDAS = Path(__file__).resolve().parent.parent / "data" / "historial_oficial" / "semanal" / "pantallas_en_bases.json"


def pantallas_en_bases():
    """{id: datos} de abiertas cuyas BASES piden pantallas interactivas aunque el título no lo diga (última corrida semanal)."""
    try: return {x["id"]: x for x in json.loads(LEIDAS.read_text(encoding="utf-8"))["abiertas"]}
    except (OSError, ValueError, KeyError): return {}


def en_alguno(textos, claves, excluir=()):
    """Como `coincide`, probando cada texto por separado: no junta «pantalla» de un ítem con «led» de otro."""
    return next((c for c in (coincide(t, claves, excluir) for t in textos) if c), None)
