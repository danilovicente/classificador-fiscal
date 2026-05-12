"""Configuração centralizada do classificador fiscal."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Config:
    """Parâmetros configuráveis do classificador fiscal.

    Instancie com valores customizados ou use ``Config()`` para os padrões.
    """

    # CNPJs da empresa (matriz e filiais, sem pontuação).
    cnpjs_proprios: set[str] = field(default_factory=lambda: {"50088393000105"})

    # Sub-pasta onde ficam os XMLs/PDFs dentro da pasta de entrada.
    subpasta_notas: str = "Notas Recebidas"

    # Sub-pasta onde ficam os comprovantes a converter.
    subpasta_comprovantes: str = "COMPROVANTES"

    # DPI para conversão de imagem para PDF.
    dpi_pdf: int = 150

    # Senhas tentadas automaticamente ao desproteger PDFs.
    senhas_conhecidas: list[str] = field(default_factory=lambda: ["1234", "123456"])

    # Se True, cria backup (.bak) antes de sobrescrever arquivos.
    criar_backup: bool = True

    # Se True, pede confirmação interativa antes de excluir intrusos.
    modo_interativo: bool = True


# Instância padrão usada pelo CLI.
_config_padrao = Config()


def get_config() -> Config:
    """Retorna a configuração padrão (singleton)."""
    return _config_padrao
