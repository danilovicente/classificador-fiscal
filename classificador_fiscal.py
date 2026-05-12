#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
classificador_fiscal.py
=======================
Classifica XMLs fiscais (NF-e e CT-e), converte comprovantes JPG → PDF
e remove senhas de PDFs protegidos.

Uso:
    python classificador_fiscal.py classificar  <caminho>
    python classificador_fiscal.py converter    <caminho>
    python classificador_fiscal.py desproteger  <caminho_pdf_ou_pasta> [--senha SENHA]

Dependências:
    pip install Pillow pypdf

Configuração:
    Edite o bloco CONFIGURAÇÕES abaixo antes de usar.
"""

import argparse
import logging
import shutil
import sys
import xml.etree.ElementTree as ET
from enum import Enum
from multiprocessing import Pool, cpu_count
from pathlib import Path
from typing import Optional, NamedTuple

try:
    from PIL import Image
except ImportError:
    print("[ERRO] Instale o Pillow: pip install Pillow", file=sys.stderr)
    sys.exit(1)

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:
    print("[ERRO] Instale o pypdf: pip install pypdf", file=sys.stderr)
    sys.exit(1)


# =============================================================================
# CONFIGURAÇÕES — edite aqui
# =============================================================================

# CNPJs da sua empresa (matriz e filiais, sem pontuação).
# CT-es cujo <dest/CNPJ> bater com algum desses serão classificados como tomador.
CNPJS_PROPRIOS: set[str] = {
    "50088393000105",
}

# Pasta-filha onde ficam os XMLs dentro da pasta de entrada.
# Estrutura esperada:  <entrada>/Notas Recebidas/XML/
#                      <entrada>/Notas Recebidas/PDF/
SUBPASTA_NOTAS = "Notas Recebidas"

# Pasta-filha onde ficam os comprovantes a converter.
SUBPASTA_COMPROVANTES = "COMPROVANTES"

# Resolução (DPI) usada ao salvar o PDF gerado a partir de imagem.
DPI_PDF = 150

# Lista de senhas conhecidas tentadas automaticamente no comando "desproteger"
# quando nenhuma senha for informada via --senha.
# Adicione aqui senhas padrão que seus fornecedores costumam usar (ex: CNPJ, datas).
SENHAS_CONHECIDAS: list[str] = [
    "1234",
    "123456",
]

# =============================================================================

# Namespaces dos portais fiscais
_NS = {
    "nfe": "http://www.portalfiscal.inf.br/nfe",
    "cte": "http://www.portalfiscal.inf.br/cte",
}

# XPaths tentados em ordem para extrair dhEmi (com e sem namespace)
_XPATHS_DHEMI = [
    ".//{http://www.portalfiscal.inf.br/nfe}dhEmi",
    ".//{http://www.portalfiscal.inf.br/cte}dhEmi",
    ".//dhEmi",
]


# =============================================================================
# Logging
# =============================================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


# =============================================================================
# Tipos
# =============================================================================

class TipoDocumento(Enum):
    NFE           = "NF-e"
    CTE_TOMADOR   = "CT-e (Tomador)"
    CTE_OUTRO     = "CT-e (Não Tomador)"
    DESCONHECIDO  = "Desconhecido"


class ResultadoXML(NamedTuple):
    caminho:  Path
    tipo:     TipoDocumento
    mes_xml:  Optional[str]   # "01"–"12" ou None
    ano_xml:  Optional[str]   # "2026" ou None
    valido:   bool
    motivo:   str             # descrição de erro quando não válido


# =============================================================================
# Helpers
# =============================================================================

def _find_any(root: ET.Element, *xpaths: str) -> Optional[ET.Element]:
    """Tenta cada xpath em ordem e retorna o primeiro resultado não-None."""
    for xpath in xpaths:
        node = root.find(xpath)
        if node is not None:
            return node
    return None


def _text(node: Optional[ET.Element]) -> str:
    """Retorna o texto do nó ou string vazia, sem espaços extras."""
    if node is None or not node.text:
        return ""
    return node.text.strip()


def _extrair_mes_ano(root: ET.Element) -> tuple[Optional[str], Optional[str]]:
    """Extrai mês ('01'–'12') e ano ('2026') do campo dhEmi."""
    node = _find_any(root, *_XPATHS_DHEMI)
    valor = _text(node)
    if len(valor) >= 7:
        return valor[5:7], valor[:4]
    return None, None


def _cnpj_dest(inf_cte: ET.Element) -> str:
    """Retorna o CNPJ do destinatário do CT-e (ou string vazia)."""
    node = _find_any(
        inf_cte,
        ".//{http://www.portalfiscal.inf.br/cte}dest"
        "/{http://www.portalfiscal.inf.br/cte}CNPJ",
        ".//dest/CNPJ",
    )
    return _text(node)


def _toma_valor(inf_cte: ET.Element) -> Optional[str]:
    """Retorna o valor do campo <toma> dentro de <toma3> ou <toma4>."""
    node = _find_any(
        inf_cte,
        ".//{http://www.portalfiscal.inf.br/cte}toma3"
        "/{http://www.portalfiscal.inf.br/cte}toma",
        ".//{http://www.portalfiscal.inf.br/cte}toma4"
        "/{http://www.portalfiscal.inf.br/cte}toma",
        ".//toma3/toma",
        ".//toma4/toma",
    )
    return _text(node) or None


# =============================================================================
# Workers (executados em paralelo)
# =============================================================================

def processar_xml_worker(caminho_xml: Path) -> ResultadoXML:
    """Analisa um arquivo XML e retorna seu tipo e período."""
    try:
        root = ET.parse(caminho_xml).getroot()
    except ET.ParseError as exc:
        return ResultadoXML(caminho_xml, TipoDocumento.DESCONHECIDO, None, None, False, str(exc))

    mes, ano = _extrair_mes_ano(root)

    # --- NF-e ---
    if root.find(".//{http://www.portalfiscal.inf.br/nfe}infNFe") is not None \
            or root.find(".//infNFe") is not None:
        return ResultadoXML(caminho_xml, TipoDocumento.NFE, mes, ano, True, "")

    # --- CT-e ---
    inf_cte = _find_any(
        root,
        ".//{http://www.portalfiscal.inf.br/cte}infCte",
        ".//infCte",
    )
    if inf_cte is not None:
        toma   = _toma_valor(inf_cte)
        dest   = _cnpj_dest(inf_cte)
        # tomador = toma==3 (destinatário paga frete) OU o CNPJ dest é nosso
        if toma == "3" or dest in CNPJS_PROPRIOS:
            tipo = TipoDocumento.CTE_TOMADOR
        else:
            tipo = TipoDocumento.CTE_OUTRO
        return ResultadoXML(caminho_xml, tipo, mes, ano, True, "")

    return ResultadoXML(caminho_xml, TipoDocumento.DESCONHECIDO, mes, ano, True, "Tipo não identificado")


def converter_imagem_worker(caminho_img: Path) -> str:
    """Converte uma imagem JPG/JPEG para PDF e remove o original."""
    try:
        caminho_pdf = caminho_img.with_suffix(".pdf")
        with Image.open(caminho_img) as img:
            img.convert("RGB").save(caminho_pdf, "PDF", resolution=float(DPI_PDF))
        caminho_img.unlink()
        return f"  ✅ {caminho_img.name}"
    except Exception as exc:
        return f"  ❌ {caminho_img.name}: {exc}"


def _tentar_abrir_pdf(caminho: Path, senha: Optional[str]) -> tuple[Optional[PdfReader], str]:
    """
    Tenta abrir um PDF, com ou sem senha.
    Retorna (reader, motivo_falha). motivo_falha é vazio em caso de sucesso.
    """
    reader = PdfReader(str(caminho))

    if not reader.is_encrypted:
        return reader, ""

    # PDF protegido — tenta a senha fornecida primeiro
    senhas_a_tentar: list[str] = []
    if senha:
        senhas_a_tentar.append(senha)
    senhas_a_tentar.extend(s for s in SENHAS_CONHECIDAS if s != senha)

    for s in senhas_a_tentar:
        if reader.decrypt(s):
            return reader, ""

    return None, "senha incorreta ou não informada"


def remover_senha_worker(args: tuple[Path, Optional[str]]) -> str:
    """
    Remove a senha de um PDF protegido, sobrescrevendo o arquivo original.
    Retorna uma string de status para exibição no log.
    """
    caminho, senha = args
    try:
        reader, motivo = _tentar_abrir_pdf(caminho, senha)

        if reader is None:
            return f"  🔒 {caminho.name}: {motivo}"

        if not PdfReader(str(caminho)).is_encrypted:
            return f"  ⬜ {caminho.name}: não estava protegido"

        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)

        # Salva sem criptografia no mesmo local (sobrescreve)
        with open(caminho, "wb") as f:
            writer.write(f)

        return f"  ✅ {caminho.name}: senha removida"

    except Exception as exc:
        return f"  ❌ {caminho.name}: {exc}"


# =============================================================================
# Workflow: classificar
# =============================================================================

def _confirmar(pergunta: str) -> bool:
    """Faz uma pergunta sim/não e retorna True para 's'."""
    return input(pergunta).strip().lower() == "s"


def executar_classificacao(caminho_input: str) -> None:
    pasta_base = Path(caminho_input).resolve()
    pasta_xml  = pasta_base / SUBPASTA_NOTAS / "XML"
    pasta_pdf  = pasta_base / SUBPASTA_NOTAS / "PDF"

    if not pasta_xml.exists():
        log.error("❌ Pasta XML não encontrada: %s", pasta_xml)
        return

    log.info("📂 Pasta base : %s", pasta_base)
    log.info("📁 XML        : %s", pasta_xml)

    # ------------------------------------------------------------------ #
    # 1. Processar XMLs em paralelo                                        #
    # ------------------------------------------------------------------ #
    arquivos_xml = sorted(pasta_xml.glob("*.xml"))
    if not arquivos_xml:
        log.warning("⚠️  Nenhum XML encontrado em %s", pasta_xml)
        return

    log.info("🔍 Processando %d XMLs...", len(arquivos_xml))

    with Pool(processes=cpu_count()) as pool:
        resultados: list[ResultadoXML] = pool.map(processar_xml_worker, arquivos_xml)

    # ------------------------------------------------------------------ #
    # 2. Detectar período predominante (mês/ano mais frequente)           #
    # ------------------------------------------------------------------ #
    from collections import Counter

    periodo_counter: Counter = Counter()
    for r in resultados:
        if r.valido and r.mes_xml and r.ano_xml:
            periodo_counter[(r.ano_xml, r.mes_xml)] += 1

    if not periodo_counter:
        log.warning("⚠️  Não foi possível detectar o período dos XMLs.")
        periodo_alvo = None
    else:
        periodo_alvo = periodo_counter.most_common(1)[0][0]
        ano_alvo, mes_alvo = periodo_alvo
        log.info("📅 Período predominante detectado: %s/%s", mes_alvo, ano_alvo)

    # ------------------------------------------------------------------ #
    # 3. Separar resultados por categoria                                  #
    # ------------------------------------------------------------------ #
    nfe_pdfs:       list[str]  = []
    cte_pdfs:       list[str]  = []
    intrusos_xml:   list[Path] = []
    invalidos:      list[Path] = []
    xmls_validos_stems:        set[str] = set()

    for res in resultados:
        if not res.valido:
            invalidos.append(res.caminho)
            continue

        # Intruso: tem período identificado E difere do período alvo
        if periodo_alvo and res.mes_xml and res.ano_xml:
            if (res.ano_xml, res.mes_xml) != periodo_alvo:
                intrusos_xml.append(res.caminho)
                continue

        xmls_validos_stems.add(res.caminho.stem)
        nome_pdf = res.caminho.stem + ".pdf"

        if res.tipo == TipoDocumento.NFE:
            nfe_pdfs.append(nome_pdf)
        elif res.tipo == TipoDocumento.CTE_TOMADOR:
            cte_pdfs.append(nome_pdf)

    # ------------------------------------------------------------------ #
    # 4. Salvar listas de PDFs                                            #
    # ------------------------------------------------------------------ #
    pasta_pdf.mkdir(parents=True, exist_ok=True)
    (pasta_pdf / "lista_nfe.txt").write_text("\n".join(sorted(nfe_pdfs)), encoding="utf-8")
    (pasta_pdf / "lista_cte.txt").write_text("\n".join(sorted(cte_pdfs)), encoding="utf-8")
    log.info("📄 lista_nfe.txt: %d entradas | lista_cte.txt: %d entradas", len(nfe_pdfs), len(cte_pdfs))

    # ------------------------------------------------------------------ #
    # 5. Órfãos: PDFs sem XML válido correspondente                       #
    # ------------------------------------------------------------------ #
    todos_pdfs = [p for p in pasta_pdf.glob("*.pdf") if p.is_file()]
    orfaos     = [p for p in todos_pdfs if p.stem not in xmls_validos_stems]

    if orfaos:
        pasta_orfaos = pasta_pdf / "orfaos"
        pasta_orfaos.mkdir(exist_ok=True)
        for p in orfaos:
            shutil.move(str(p), str(pasta_orfaos / p.name))
        log.info("📁 %d PDF(s) órfão(s) movidos para 'orfaos'.", len(orfaos))

    # ------------------------------------------------------------------ #
    # 6. XMLs inválidos (parse error)                                     #
    # ------------------------------------------------------------------ #
    if invalidos:
        log.warning("⚠️  %d XML(s) com erro de leitura:", len(invalidos))
        for p in invalidos:
            log.warning("    • %s", p.name)

    # ------------------------------------------------------------------ #
    # 7. Intrusos: XMLs (e PDFs) de outros períodos                      #
    # ------------------------------------------------------------------ #
    if intrusos_xml:
        log.warning("🚨 %d XML(s) de outros períodos detectados:", len(intrusos_xml))
        for p in intrusos_xml:
            log.warning("    • %s", p.name)

        if _confirmar("🗑️  Deseja excluir esses XMLs e seus PDFs correspondentes? (s/N): "):
            removidos = 0
            for f_xml in intrusos_xml:
                f_xml.unlink(missing_ok=True)
                pdf_par = pasta_pdf / (f_xml.stem + ".pdf")
                if pdf_par.exists():
                    pdf_par.unlink()
                    removidos += 1
            log.info("✨ %d intruso(s) removido(s).", len(intrusos_xml))
        else:
            log.info("ℹ️  Intrusos mantidos.")

    # ------------------------------------------------------------------ #
    # 8. Resumo final                                                     #
    # ------------------------------------------------------------------ #
    log.info("")
    log.info("═" * 50)
    log.info("  RESUMO — %s", pasta_base.name)
    log.info("═" * 50)
    log.info("  NF-e classificadas   : %d", len(nfe_pdfs))
    log.info("  CT-e (tomador)       : %d", len(cte_pdfs))
    log.info("  PDFs órfãos movidos  : %d", len(orfaos))
    log.info("  XMLs inválidos       : %d", len(invalidos))
    log.info("  XMLs intrusos        : %d", len(intrusos_xml))
    log.info("═" * 50)


# =============================================================================
# Workflow: converter
# =============================================================================

def executar_conversao(caminho_input: str) -> None:
    pasta_comp = Path(caminho_input).resolve() / SUBPASTA_COMPROVANTES

    if not pasta_comp.exists():
        log.error("❌ Pasta não encontrada: %s", pasta_comp)
        return

    extensoes = ("*.jpg", "*.jpeg", "*.JPG", "*.JPEG")
    arquivos: list[Path] = []
    for ext in extensoes:
        arquivos.extend(pasta_comp.glob(ext))

    if not arquivos:
        log.info("ℹ️  Nenhuma imagem encontrada em %s", pasta_comp)
        return

    log.info("⚡ Convertendo %d comprovante(s) para PDF...", len(arquivos))

    with Pool(processes=cpu_count()) as pool:
        resultados = pool.map(converter_imagem_worker, arquivos)

    for msg in resultados:
        log.info(msg)

    sucessos = sum(1 for m in resultados if m.startswith("  ✅"))
    falhas   = len(resultados) - sucessos
    log.info("✨ Concluído: %d convertido(s), %d falha(s).", sucessos, falhas)


# =============================================================================
# Workflow: desproteger
# =============================================================================

def executar_remover_senha(caminho_input: str, senha: Optional[str]) -> None:
    """
    Remove a proteção por senha de um PDF ou de todos os PDFs de uma pasta.

    - Se <caminho_input> for um arquivo .pdf: processa apenas ele.
    - Se for uma pasta: processa todos os PDFs encontrados recursivamente.
    - A senha pode ser fornecida via --senha. Se omitida, tenta as senhas
      listadas em SENHAS_CONHECIDAS automaticamente.
    - Os arquivos são sobrescritos no local (sem cópia de segurança).
    """
    alvo = Path(caminho_input).resolve()

    if alvo.is_file():
        if alvo.suffix.lower() != ".pdf":
            log.error("❌ O arquivo informado não é um PDF: %s", alvo)
            return
        arquivos = [alvo]
    elif alvo.is_dir():
        arquivos = sorted(alvo.rglob("*.pdf"))
    else:
        log.error("❌ Caminho não encontrado: %s", alvo)
        return

    if not arquivos:
        log.info("ℹ️  Nenhum PDF encontrado em %s", alvo)
        return

    log.info("🔓 Removendo senhas de %d PDF(s)...", len(arquivos))
    if not senha:
        log.info("ℹ️  Nenhuma senha informada — tentando SENHAS_CONHECIDAS (%d senhas).", len(SENHAS_CONHECIDAS))

    # Passa (caminho, senha) como tupla para o worker (Pool.map aceita 1 argumento)
    tarefas = [(p, senha) for p in arquivos]

    with Pool(processes=cpu_count()) as pool:
        resultados = pool.map(remover_senha_worker, tarefas)

    for msg in resultados:
        log.info(msg)

    sucessos  = sum(1 for m in resultados if "senha removida"      in m)
    ignorados = sum(1 for m in resultados if "não estava protegido" in m)
    falhas    = len(resultados) - sucessos - ignorados

    log.info("")
    log.info("═" * 50)
    log.info("  RESUMO — desproteger")
    log.info("═" * 50)
    log.info("  Senhas removidas     : %d", sucessos)
    log.info("  Já sem proteção      : %d", ignorados)
    log.info("  Falhas               : %d", falhas)
    log.info("═" * 50)


# =============================================================================
# =============================================================================

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Classificador de XMLs fiscais, conversor de comprovantes e removedor de senhas de PDF.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Exemplos:\n"
            "  python classificador_fiscal.py classificar  ./Abril-2026\n"
            "  python classificador_fiscal.py converter    ./Abril-2026\n"
            "  python classificador_fiscal.py desproteger  ./Abril-2026/Notas\\ Recebidas/PDF\n"
            "  python classificador_fiscal.py desproteger  ./nota.pdf --senha 123456\n"
        ),
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    for cmd, help_txt in [
        ("classificar", "Classifica XMLs e organiza PDFs correspondentes."),
        ("converter",   "Converte imagens JPG/JPEG para PDF."),
    ]:
        p = sub.add_parser(cmd, help=help_txt)
        p.add_argument("caminho", help="Caminho para a pasta de trabalho.")

    p_desp = sub.add_parser(
        "desproteger",
        help="Remove senha de um PDF ou de todos os PDFs de uma pasta.",
    )
    p_desp.add_argument("caminho", help="Arquivo .pdf ou pasta contendo PDFs.")
    p_desp.add_argument(
        "--senha",
        default=None,
        metavar="SENHA",
        help="Senha a usar. Se omitida, tenta as senhas em SENHAS_CONHECIDAS.",
    )

    return parser


def main() -> None:
    args = _build_parser().parse_args()

    if args.comando == "classificar":
        executar_classificacao(args.caminho)
    elif args.comando == "converter":
        executar_conversao(args.caminho)
    elif args.comando == "desproteger":
        executar_remover_senha(args.caminho, getattr(args, "senha", None))


if __name__ == "__main__":
    main()
