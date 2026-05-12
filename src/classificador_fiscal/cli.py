"""Interface de linha de comando do classificador fiscal."""

from __future__ import annotations

import argparse
import logging
import sys

from classificador_fiscal.config import Config, get_config
from classificador_fiscal.workflows import (
    executar_classificacao,
    executar_conversao,
    executar_remover_senha,
)

log = logging.getLogger(__name__)


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Classificador de XMLs fiscais, conversor de comprovantes "
            "e removedor de senhas de PDF."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Exemplos:\n"
            "  classificador-fiscal classificar  ./Abril-2026\n"
            "  classificador-fiscal converter    ./Abril-2026\n"
            "  classificador-fiscal desproteger  ./Abril-2026/Notas\\ Recebidas/PDF\n"
            "  classificador-fiscal desproteger  ./nota.pdf --senha 123456\n"
        ),
    )
    parser.add_argument(
        "--sem-backup",
        action="store_true",
        default=False,
        help="Nao cria backups (.bak) antes de sobrescrever arquivos.",
    )
    parser.add_argument(
        "--nao-interativo",
        action="store_true",
        default=False,
        help="Nao pede confirmacao interativa (assume 'sim' para tudo).",
    )

    sub = parser.add_subparsers(dest="comando", required=True)

    for cmd, help_txt in [
        ("classificar", "Classifica XMLs e organiza PDFs correspondentes."),
        ("converter", "Converte imagens JPG/JPEG para PDF."),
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
        help="Senha a usar. Se omitida, tenta as senhas conhecidas.",
    )

    return parser


def main() -> None:
    _setup_logging()
    parser = _build_parser()
    args = parser.parse_args()

    config: Config = get_config()

    if args.sem_backup:
        config.criar_backup = False
    if args.nao_interativo:
        config.modo_interativo = False

    if args.comando == "classificar":
        executar_classificacao(args.caminho, config)
    elif args.comando == "converter":
        executar_conversao(args.caminho, config)
    elif args.comando == "desproteger":
        executar_remover_senha(args.caminho, args.senha, config)


if __name__ == "__main__":
    main()
