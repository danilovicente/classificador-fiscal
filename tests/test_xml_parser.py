"""Testes para o módulo xml_parser."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from classificador_fiscal.config import Config
from classificador_fiscal.xml_parser import TipoDocumento, processar_xml

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_CTE = "http://www.portalfiscal.inf.br/cte"


def _escrever_xml(tmp_path: Path, nome: str, conteudo: str) -> Path:
    caminho = tmp_path / nome
    caminho.write_text(conteudo, encoding="utf-8")
    return caminho


@pytest.fixture()
def config() -> Config:
    return Config(cnpjs_proprios={"12345678000100"})


class TestProcessarXmlNfe:
    def test_nfe_com_namespace(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <nfeProc xmlns="{NS_NFE}">
              <NFe>
                <infNFe>
                  <ide>
                    <dhEmi>2026-03-15T10:00:00-03:00</dhEmi>
                  </ide>
                </infNFe>
              </NFe>
            </nfeProc>
        """)
        caminho = _escrever_xml(tmp_path, "nfe.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.tipo == TipoDocumento.NFE
        assert resultado.valido is True
        assert resultado.mes_xml == "03"
        assert resultado.ano_xml == "2026"

    def test_nfe_sem_namespace(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent("""\
            <?xml version="1.0"?>
            <nfeProc>
              <NFe>
                <infNFe>
                  <ide>
                    <dhEmi>2025-12-01T08:00:00</dhEmi>
                  </ide>
                </infNFe>
              </NFe>
            </nfeProc>
        """)
        caminho = _escrever_xml(tmp_path, "nfe_sem_ns.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.tipo == TipoDocumento.NFE
        assert resultado.valido is True
        assert resultado.mes_xml == "12"
        assert resultado.ano_xml == "2025"


class TestProcessarXmlCte:
    def test_cte_tomador_toma3(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <cteProc xmlns="{NS_CTE}">
              <CTe>
                <infCte>
                  <ide>
                    <dhEmi>2026-04-10T14:30:00-03:00</dhEmi>
                    <toma3>
                      <toma>3</toma>
                    </toma3>
                  </ide>
                  <dest>
                    <CNPJ>99999999000199</CNPJ>
                  </dest>
                </infCte>
              </CTe>
            </cteProc>
        """)
        caminho = _escrever_xml(tmp_path, "cte_toma3.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.tipo == TipoDocumento.CTE_TOMADOR
        assert resultado.mes_xml == "04"
        assert resultado.ano_xml == "2026"

    def test_cte_tomador_por_cnpj(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <cteProc xmlns="{NS_CTE}">
              <CTe>
                <infCte>
                  <ide>
                    <dhEmi>2026-01-20T09:00:00</dhEmi>
                    <toma3>
                      <toma>0</toma>
                    </toma3>
                  </ide>
                  <dest>
                    <CNPJ>12345678000100</CNPJ>
                  </dest>
                </infCte>
              </CTe>
            </cteProc>
        """)
        caminho = _escrever_xml(tmp_path, "cte_cnpj.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.tipo == TipoDocumento.CTE_TOMADOR

    def test_cte_outro(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <cteProc xmlns="{NS_CTE}">
              <CTe>
                <infCte>
                  <ide>
                    <dhEmi>2026-02-05T11:00:00</dhEmi>
                    <toma3>
                      <toma>0</toma>
                    </toma3>
                  </ide>
                  <dest>
                    <CNPJ>99999999000199</CNPJ>
                  </dest>
                </infCte>
              </CTe>
            </cteProc>
        """)
        caminho = _escrever_xml(tmp_path, "cte_outro.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.tipo == TipoDocumento.CTE_OUTRO


class TestProcessarXmlErros:
    def test_xml_invalido(self, tmp_path: Path, config: Config) -> None:
        caminho = _escrever_xml(tmp_path, "invalido.xml", "<<< not xml >>>")
        resultado = processar_xml(caminho, config)

        assert resultado.valido is False
        assert resultado.tipo == TipoDocumento.DESCONHECIDO

    def test_xml_tipo_desconhecido(self, tmp_path: Path, config: Config) -> None:
        xml = '<?xml version="1.0"?><root><algo>teste</algo></root>'
        caminho = _escrever_xml(tmp_path, "desconhecido.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.valido is True
        assert resultado.tipo == TipoDocumento.DESCONHECIDO
        assert resultado.motivo == "Tipo não identificado"

    def test_dhemi_curto(self, tmp_path: Path, config: Config) -> None:
        xml = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <nfeProc xmlns="{NS_NFE}">
              <NFe>
                <infNFe>
                  <ide>
                    <dhEmi>2026</dhEmi>
                  </ide>
                </infNFe>
              </NFe>
            </nfeProc>
        """)
        caminho = _escrever_xml(tmp_path, "dhemi_curto.xml", xml)
        resultado = processar_xml(caminho, config)

        assert resultado.valido is True
        assert resultado.mes_xml is None
        assert resultado.ano_xml is None
