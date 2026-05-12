"""Parsing e classificação de XMLs fiscais (NF-e e CT-e)."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from enum import Enum
from pathlib import Path
from typing import NamedTuple

from classificador_fiscal.config import Config

_NS_NFE = "http://www.portalfiscal.inf.br/nfe"
_NS_CTE = "http://www.portalfiscal.inf.br/cte"

_XPATHS_DHEMI = [
    f".//{{{_NS_NFE}}}dhEmi",
    f".//{{{_NS_CTE}}}dhEmi",
    ".//dhEmi",
]


class TipoDocumento(Enum):
    NFE = "NF-e"
    CTE_TOMADOR = "CT-e (Tomador)"
    CTE_OUTRO = "CT-e (Não Tomador)"
    DESCONHECIDO = "Desconhecido"


class ResultadoXML(NamedTuple):
    caminho: Path
    tipo: TipoDocumento
    mes_xml: str | None
    ano_xml: str | None
    valido: bool
    motivo: str


def _find_any(root: ET.Element, *xpaths: str) -> ET.Element | None:
    for xpath in xpaths:
        node = root.find(xpath)
        if node is not None:
            return node
    return None


def _text(node: ET.Element | None) -> str:
    if node is None or not node.text:
        return ""
    return node.text.strip()


def _extrair_mes_ano(root: ET.Element) -> tuple[str | None, str | None]:
    node = _find_any(root, *_XPATHS_DHEMI)
    valor = _text(node)
    if len(valor) >= 7:
        return valor[5:7], valor[:4]
    return None, None


def _cnpj_dest(inf_cte: ET.Element) -> str:
    node = _find_any(
        inf_cte,
        f".//{{{_NS_CTE}}}dest/{{{_NS_CTE}}}CNPJ",
        ".//dest/CNPJ",
    )
    return _text(node)


def _toma_valor(inf_cte: ET.Element) -> str | None:
    node = _find_any(
        inf_cte,
        f".//{{{_NS_CTE}}}toma3/{{{_NS_CTE}}}toma",
        f".//{{{_NS_CTE}}}toma4/{{{_NS_CTE}}}toma",
        ".//toma3/toma",
        ".//toma4/toma",
    )
    return _text(node) or None


def processar_xml(caminho_xml: Path, config: Config) -> ResultadoXML:
    """Analisa um arquivo XML e retorna seu tipo e período."""
    try:
        root = ET.parse(caminho_xml).getroot()
    except ET.ParseError as exc:
        return ResultadoXML(caminho_xml, TipoDocumento.DESCONHECIDO, None, None, False, str(exc))

    mes, ano = _extrair_mes_ano(root)

    # NF-e
    if (
        root.find(f".//{{{_NS_NFE}}}infNFe") is not None
        or root.find(".//infNFe") is not None
    ):
        return ResultadoXML(caminho_xml, TipoDocumento.NFE, mes, ano, True, "")

    # CT-e
    inf_cte = _find_any(
        root,
        f".//{{{_NS_CTE}}}infCte",
        ".//infCte",
    )
    if inf_cte is not None:
        toma = _toma_valor(inf_cte)
        dest = _cnpj_dest(inf_cte)
        if toma == "3" or dest in config.cnpjs_proprios:
            tipo = TipoDocumento.CTE_TOMADOR
        else:
            tipo = TipoDocumento.CTE_OUTRO
        return ResultadoXML(caminho_xml, tipo, mes, ano, True, "")

    return ResultadoXML(
        caminho_xml, TipoDocumento.DESCONHECIDO, mes, ano, True, "Tipo não identificado"
    )
