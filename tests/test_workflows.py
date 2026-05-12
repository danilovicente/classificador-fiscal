"""Testes para os workflows (classificar, converter, desproteger)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest
from PIL import Image
from pypdf import PdfReader, PdfWriter

from classificador_fiscal.config import Config
from classificador_fiscal.workflows import (
    _converter_imagem,
    _criar_backup,
    _listar_imagens,
    _remover_senha,
    executar_classificacao,
    executar_conversao,
    executar_remover_senha,
)

NS_NFE = "http://www.portalfiscal.inf.br/nfe"
NS_CTE = "http://www.portalfiscal.inf.br/cte"


@pytest.fixture()
def config() -> Config:
    return Config(
        cnpjs_proprios={"12345678000100"},
        criar_backup=False,
        modo_interativo=False,
    )


@pytest.fixture()
def config_com_backup() -> Config:
    return Config(
        cnpjs_proprios={"12345678000100"},
        criar_backup=True,
        modo_interativo=False,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


class TestCriarBackup:
    def test_cria_backup(self, tmp_path: Path) -> None:
        arquivo = tmp_path / "teste.pdf"
        arquivo.write_text("conteudo")

        backup = _criar_backup(arquivo)

        assert backup.exists()
        assert backup.name == "teste.pdf.bak"
        assert backup.read_text() == "conteudo"


class TestListarImagens:
    def test_lista_jpg_case_insensitive(self, tmp_path: Path) -> None:
        (tmp_path / "foto1.jpg").touch()
        (tmp_path / "foto2.JPEG").touch()
        (tmp_path / "foto3.JPG").touch()
        (tmp_path / "doc.pdf").touch()
        (tmp_path / "texto.txt").touch()

        result = _listar_imagens(tmp_path)

        nomes = [p.name for p in result]
        assert "foto1.jpg" in nomes
        assert "foto2.JPEG" in nomes
        assert "foto3.JPG" in nomes
        assert "doc.pdf" not in nomes


# ---------------------------------------------------------------------------
# Workflow: converter
# ---------------------------------------------------------------------------


def _criar_jpg(caminho: Path, size: tuple[int, int] = (100, 100)) -> Path:
    img = Image.new("RGB", size, color="red")
    img.save(caminho, "JPEG")
    return caminho


class TestConverterImagem:
    def test_converte_jpg_para_pdf(self, tmp_path: Path) -> None:
        jpg = _criar_jpg(tmp_path / "comprovante.jpg")

        msg = _converter_imagem(jpg, dpi=150, criar_backup=False)

        assert msg.startswith("  OK")
        assert (tmp_path / "comprovante.pdf").exists()
        assert not jpg.exists()

    def test_converte_com_backup(self, tmp_path: Path) -> None:
        jpg = _criar_jpg(tmp_path / "comprovante.jpg")

        msg = _converter_imagem(jpg, dpi=150, criar_backup=True)

        assert msg.startswith("  OK")
        assert (tmp_path / "comprovante.pdf").exists()
        assert (tmp_path / "comprovante.jpg.bak").exists()

    def test_arquivo_invalido(self, tmp_path: Path) -> None:
        fake = tmp_path / "falso.jpg"
        fake.write_text("nao e uma imagem")

        msg = _converter_imagem(fake, dpi=150, criar_backup=False)

        assert msg.startswith("  ERRO")


class TestExecutarConversao:
    def test_converte_pasta(self, tmp_path: Path, config: Config) -> None:
        comp_dir = tmp_path / config.subpasta_comprovantes
        comp_dir.mkdir()
        _criar_jpg(comp_dir / "foto1.jpg")
        _criar_jpg(comp_dir / "foto2.jpeg")

        executar_conversao(str(tmp_path), config)

        assert (comp_dir / "foto1.pdf").exists()
        assert (comp_dir / "foto2.pdf").exists()

    def test_pasta_inexistente(self, tmp_path: Path, config: Config) -> None:
        executar_conversao(str(tmp_path), config)


# ---------------------------------------------------------------------------
# Workflow: desproteger
# ---------------------------------------------------------------------------


def _criar_pdf_protegido(caminho: Path, senha: str) -> Path:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.encrypt(senha)
    with open(caminho, "wb") as f:
        writer.write(f)
    return caminho


def _criar_pdf_simples(caminho: Path) -> Path:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    with open(caminho, "wb") as f:
        writer.write(f)
    return caminho


class TestRemoverSenha:
    def test_remove_senha_conhecida(self, tmp_path: Path, config: Config) -> None:
        pdf = _criar_pdf_protegido(tmp_path / "protegido.pdf", "1234")

        msg = _remover_senha(pdf, None, config)

        assert "senha removida" in msg
        reader = PdfReader(pdf)
        assert not reader.is_encrypted

    def test_remove_senha_informada(self, tmp_path: Path, config: Config) -> None:
        pdf = _criar_pdf_protegido(tmp_path / "protegido.pdf", "minha_senha_secreta")

        msg = _remover_senha(pdf, "minha_senha_secreta", config)

        assert "senha removida" in msg

    def test_senha_incorreta(self, tmp_path: Path, config: Config) -> None:
        pdf = _criar_pdf_protegido(tmp_path / "protegido.pdf", "impossivel_de_adivinhar_xyz")

        msg = _remover_senha(pdf, None, config)

        assert "PROTEGIDO" in msg

    def test_pdf_sem_senha(self, tmp_path: Path, config: Config) -> None:
        pdf = _criar_pdf_simples(tmp_path / "normal.pdf")

        msg = _remover_senha(pdf, None, config)

        assert "nao estava protegido" in msg

    def test_remove_com_backup(self, tmp_path: Path, config_com_backup: Config) -> None:
        pdf = _criar_pdf_protegido(tmp_path / "protegido.pdf", "1234")

        msg = _remover_senha(pdf, None, config_com_backup)

        assert "senha removida" in msg
        assert (tmp_path / "protegido.pdf.bak").exists()


class TestExecutarRemoverSenha:
    def test_processa_pasta_recursivamente(self, tmp_path: Path, config: Config) -> None:
        sub = tmp_path / "sub"
        sub.mkdir()
        _criar_pdf_protegido(tmp_path / "a.pdf", "1234")
        _criar_pdf_protegido(sub / "b.pdf", "1234")

        executar_remover_senha(str(tmp_path), None, config)

        assert not PdfReader(tmp_path / "a.pdf").is_encrypted
        assert not PdfReader(sub / "b.pdf").is_encrypted

    def test_arquivo_nao_pdf(self, tmp_path: Path, config: Config) -> None:
        txt = tmp_path / "arquivo.txt"
        txt.write_text("nao e pdf")

        executar_remover_senha(str(txt), None, config)


# ---------------------------------------------------------------------------
# Workflow: classificar
# ---------------------------------------------------------------------------


def _montar_estrutura_nfe(
    tmp_path: Path, config: Config, n_xmls: int = 3, mes: str = "03", ano: str = "2026"
) -> Path:
    """Cria estrutura de pastas com N NF-es do mesmo periodo."""
    xml_dir = tmp_path / config.subpasta_notas / "XML"
    pdf_dir = tmp_path / config.subpasta_notas / "PDF"
    xml_dir.mkdir(parents=True)
    pdf_dir.mkdir(parents=True)

    for i in range(n_xmls):
        nome = f"nfe_{i:03d}"
        xml_content = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <nfeProc xmlns="{NS_NFE}">
              <NFe>
                <infNFe>
                  <ide>
                    <dhEmi>{ano}-{mes}-15T10:00:00-03:00</dhEmi>
                  </ide>
                </infNFe>
              </NFe>
            </nfeProc>
        """)
        (xml_dir / f"{nome}.xml").write_text(xml_content, encoding="utf-8")
        _criar_pdf_simples(pdf_dir / f"{nome}.pdf")

    return tmp_path


class TestExecutarClassificacao:
    def test_classifica_nfes(self, tmp_path: Path, config: Config) -> None:
        _montar_estrutura_nfe(tmp_path, config, n_xmls=3)

        executar_classificacao(str(tmp_path), config)

        pdf_dir = tmp_path / config.subpasta_notas / "PDF"
        lista_nfe = (pdf_dir / "lista_nfe.txt").read_text(encoding="utf-8")
        assert "nfe_000.pdf" in lista_nfe
        assert "nfe_001.pdf" in lista_nfe
        assert "nfe_002.pdf" in lista_nfe

    def test_move_orfaos(self, tmp_path: Path, config: Config) -> None:
        _montar_estrutura_nfe(tmp_path, config, n_xmls=1)
        pdf_dir = tmp_path / config.subpasta_notas / "PDF"
        _criar_pdf_simples(pdf_dir / "sem_xml.pdf")

        executar_classificacao(str(tmp_path), config)

        assert (pdf_dir / "orfaos" / "sem_xml.pdf").exists()

    def test_detecta_intrusos(self, tmp_path: Path, config: Config) -> None:
        _montar_estrutura_nfe(tmp_path, config, n_xmls=3, mes="03", ano="2026")
        xml_dir = tmp_path / config.subpasta_notas / "XML"

        intruso = textwrap.dedent(f"""\
            <?xml version="1.0"?>
            <nfeProc xmlns="{NS_NFE}">
              <NFe>
                <infNFe>
                  <ide>
                    <dhEmi>2025-11-01T10:00:00</dhEmi>
                  </ide>
                </infNFe>
              </NFe>
            </nfeProc>
        """)
        (xml_dir / "intruso.xml").write_text(intruso, encoding="utf-8")

        executar_classificacao(str(tmp_path), config)

        assert not (xml_dir / "intruso.xml").exists()

    def test_pasta_xml_inexistente(self, tmp_path: Path, config: Config) -> None:
        executar_classificacao(str(tmp_path), config)

    def test_sem_xmls(self, tmp_path: Path, config: Config) -> None:
        xml_dir = tmp_path / config.subpasta_notas / "XML"
        xml_dir.mkdir(parents=True)

        executar_classificacao(str(tmp_path), config)
