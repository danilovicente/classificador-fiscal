"""Workflows principais: classificar, converter e desproteger."""

from __future__ import annotations

import logging
import shutil
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter

from classificador_fiscal.config import Config
from classificador_fiscal.xml_parser import ResultadoXML, TipoDocumento, processar_xml

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _confirmar(pergunta: str) -> bool:
    return input(pergunta).strip().lower() == "s"


def _criar_backup(caminho: Path) -> Path:
    """Cria cópia de segurança (.bak) e retorna o caminho do backup."""
    backup = caminho.with_suffix(caminho.suffix + ".bak")
    shutil.copy2(caminho, backup)
    return backup


def _listar_imagens(pasta: Path) -> list[Path]:
    """Retorna todos os JPG/JPEG da pasta (case-insensitive)."""
    return sorted(
        p for p in pasta.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg"}
    )


# ---------------------------------------------------------------------------
# Workflow: classificar
# ---------------------------------------------------------------------------


def _processar_xml_wrapper(args: tuple[Path, Config]) -> ResultadoXML:
    caminho, config = args
    return processar_xml(caminho, config)


def executar_classificacao(caminho_input: str, config: Config) -> None:
    pasta_base = Path(caminho_input).resolve()
    pasta_xml = pasta_base / config.subpasta_notas / "XML"
    pasta_pdf = pasta_base / config.subpasta_notas / "PDF"

    if not pasta_xml.exists():
        log.error("Pasta XML nao encontrada: %s", pasta_xml)
        return

    log.info("Pasta base : %s", pasta_base)
    log.info("XML        : %s", pasta_xml)

    arquivos_xml = sorted(pasta_xml.glob("*.xml"))
    if not arquivos_xml:
        log.warning("Nenhum XML encontrado em %s", pasta_xml)
        return

    log.info("Processando %d XMLs...", len(arquivos_xml))

    tarefas = [(arq, config) for arq in arquivos_xml]
    with ThreadPoolExecutor() as executor:
        resultados = list(executor.map(_processar_xml_wrapper, tarefas))

    # Detectar periodo predominante
    periodo_counter: Counter[tuple[str, str]] = Counter()
    for r in resultados:
        if r.valido and r.mes_xml and r.ano_xml:
            periodo_counter[(r.ano_xml, r.mes_xml)] += 1

    periodo_alvo: tuple[str, str] | None = None
    if not periodo_counter:
        log.warning("Nao foi possivel detectar o periodo dos XMLs.")
    else:
        periodo_alvo = periodo_counter.most_common(1)[0][0]
        ano_alvo, mes_alvo = periodo_alvo
        log.info("Periodo predominante detectado: %s/%s", mes_alvo, ano_alvo)

    # Separar resultados por categoria
    nfe_pdfs: list[str] = []
    cte_pdfs: list[str] = []
    intrusos_xml: list[Path] = []
    invalidos: list[Path] = []
    xmls_validos_stems: set[str] = set()

    for res in resultados:
        if not res.valido:
            invalidos.append(res.caminho)
            continue

        is_intruso = (
            periodo_alvo
            and res.mes_xml
            and res.ano_xml
            and (res.ano_xml, res.mes_xml) != periodo_alvo
        )
        if is_intruso:
            intrusos_xml.append(res.caminho)
            continue

        xmls_validos_stems.add(res.caminho.stem)
        nome_pdf = res.caminho.stem + ".pdf"

        if res.tipo == TipoDocumento.NFE:
            nfe_pdfs.append(nome_pdf)
        elif res.tipo == TipoDocumento.CTE_TOMADOR:
            cte_pdfs.append(nome_pdf)

    # Salvar listas de PDFs
    pasta_pdf.mkdir(parents=True, exist_ok=True)
    (pasta_pdf / "lista_nfe.txt").write_text("\n".join(sorted(nfe_pdfs)), encoding="utf-8")
    (pasta_pdf / "lista_cte.txt").write_text("\n".join(sorted(cte_pdfs)), encoding="utf-8")
    log.info(
        "lista_nfe.txt: %d entradas | lista_cte.txt: %d entradas",
        len(nfe_pdfs),
        len(cte_pdfs),
    )

    # Orfaos: PDFs sem XML valido correspondente
    todos_pdfs = [p for p in pasta_pdf.glob("*.pdf") if p.is_file()]
    orfaos = [p for p in todos_pdfs if p.stem not in xmls_validos_stems]

    if orfaos:
        pasta_orfaos = pasta_pdf / "orfaos"
        pasta_orfaos.mkdir(exist_ok=True)
        for p in orfaos:
            shutil.move(p, pasta_orfaos / p.name)
        log.info("%d PDF(s) orfao(s) movidos para 'orfaos'.", len(orfaos))

    # XMLs invalidos (parse error)
    if invalidos:
        log.warning("%d XML(s) com erro de leitura:", len(invalidos))
        for p in invalidos:
            log.warning("    - %s", p.name)

    # Intrusos: XMLs de outros periodos
    if intrusos_xml:
        log.warning("%d XML(s) de outros periodos detectados:", len(intrusos_xml))
        for p in intrusos_xml:
            log.warning("    - %s", p.name)

        excluir = (
            not config.modo_interativo
            or _confirmar("Deseja excluir esses XMLs e seus PDFs correspondentes? (s/N): ")
        )
        if excluir:
            for f_xml in intrusos_xml:
                f_xml.unlink(missing_ok=True)
                pdf_par = pasta_pdf / (f_xml.stem + ".pdf")
                if pdf_par.exists():
                    pdf_par.unlink()
            log.info("%d intruso(s) removido(s).", len(intrusos_xml))
        else:
            log.info("Intrusos mantidos.")

    # Resumo
    log.info("")
    log.info("=" * 50)
    log.info("  RESUMO - %s", pasta_base.name)
    log.info("=" * 50)
    log.info("  NF-e classificadas   : %d", len(nfe_pdfs))
    log.info("  CT-e (tomador)       : %d", len(cte_pdfs))
    log.info("  PDFs orfaos movidos  : %d", len(orfaos))
    log.info("  XMLs invalidos       : %d", len(invalidos))
    log.info("  XMLs intrusos        : %d", len(intrusos_xml))
    log.info("=" * 50)


# ---------------------------------------------------------------------------
# Workflow: converter
# ---------------------------------------------------------------------------


def _converter_imagem(caminho_img: Path, dpi: int, criar_backup: bool) -> str:
    """Converte uma imagem JPG/JPEG para PDF."""
    try:
        caminho_pdf = caminho_img.with_suffix(".pdf")

        if criar_backup:
            _criar_backup(caminho_img)

        with Image.open(caminho_img) as img:
            img.convert("RGB").save(caminho_pdf, "PDF", resolution=float(dpi))

        caminho_img.unlink()
        return f"  OK {caminho_img.name}"
    except Exception as exc:
        return f"  ERRO {caminho_img.name}: {exc}"


def executar_conversao(caminho_input: str, config: Config) -> None:
    pasta_comp = Path(caminho_input).resolve() / config.subpasta_comprovantes

    if not pasta_comp.exists():
        log.error("Pasta nao encontrada: %s", pasta_comp)
        return

    arquivos = _listar_imagens(pasta_comp)
    if not arquivos:
        log.info("Nenhuma imagem encontrada em %s", pasta_comp)
        return

    log.info("Convertendo %d comprovante(s) para PDF...", len(arquivos))

    resultados: list[str] = []
    with ThreadPoolExecutor() as executor:
        futures = {
            executor.submit(_converter_imagem, arq, config.dpi_pdf, config.criar_backup): arq
            for arq in arquivos
        }
        for future in as_completed(futures):
            resultados.append(future.result())

    for msg in resultados:
        log.info(msg)

    sucessos = sum(1 for m in resultados if m.startswith("  OK"))
    falhas = len(resultados) - sucessos
    log.info("Concluido: %d convertido(s), %d falha(s).", sucessos, falhas)


# ---------------------------------------------------------------------------
# Workflow: desproteger
# ---------------------------------------------------------------------------


def _tentar_abrir_pdf(
    caminho: Path, senha: str | None, senhas_conhecidas: list[str]
) -> tuple[PdfReader | None, str]:
    reader = PdfReader(caminho)

    if not reader.is_encrypted:
        return reader, ""

    senhas_a_tentar: list[str] = []
    if senha:
        senhas_a_tentar.append(senha)
    senhas_a_tentar.extend(s for s in senhas_conhecidas if s != senha)

    for s in senhas_a_tentar:
        if reader.decrypt(s):
            return reader, ""

    return None, "senha incorreta ou nao informada"


def _remover_senha(caminho: Path, senha: str | None, config: Config) -> str:
    try:
        reader, motivo = _tentar_abrir_pdf(caminho, senha, config.senhas_conhecidas)

        if reader is None:
            return f"  PROTEGIDO {caminho.name}: {motivo}"

        if not PdfReader(caminho).is_encrypted:
            return f"  IGNORADO {caminho.name}: nao estava protegido"

        if config.criar_backup:
            _criar_backup(caminho)

        writer = PdfWriter()
        for page in reader.pages:
            writer.add_page(page)

        with open(caminho, "wb") as f:
            writer.write(f)

        return f"  OK {caminho.name}: senha removida"

    except Exception as exc:
        return f"  ERRO {caminho.name}: {exc}"


def executar_remover_senha(caminho_input: str, senha: str | None, config: Config) -> None:
    """Remove a protecao por senha de um PDF ou de todos os PDFs de uma pasta."""
    alvo = Path(caminho_input).resolve()

    if alvo.is_file():
        if alvo.suffix.lower() != ".pdf":
            log.error("O arquivo informado nao e um PDF: %s", alvo)
            return
        arquivos = [alvo]
    elif alvo.is_dir():
        arquivos = sorted(alvo.rglob("*.pdf"))
    else:
        log.error("Caminho nao encontrado: %s", alvo)
        return

    if not arquivos:
        log.info("Nenhum PDF encontrado em %s", alvo)
        return

    log.info("Removendo senhas de %d PDF(s)...", len(arquivos))
    if not senha:
        log.info(
            "Nenhuma senha informada — tentando senhas conhecidas (%d senhas).",
            len(config.senhas_conhecidas),
        )

    resultados: list[str] = []
    with ThreadPoolExecutor() as executor:
        futures = {
            executor.submit(_remover_senha, p, senha, config): p
            for p in arquivos
        }
        for future in as_completed(futures):
            resultados.append(future.result())

    for msg in resultados:
        log.info(msg)

    sucessos = sum(1 for m in resultados if "senha removida" in m)
    ignorados = sum(1 for m in resultados if "nao estava protegido" in m)
    falhas = len(resultados) - sucessos - ignorados

    log.info("")
    log.info("=" * 50)
    log.info("  RESUMO - desproteger")
    log.info("=" * 50)
    log.info("  Senhas removidas     : %d", sucessos)
    log.info("  Ja sem protecao      : %d", ignorados)
    log.info("  Falhas               : %d", falhas)
    log.info("=" * 50)
