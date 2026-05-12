"""Testes para o módulo de configuração."""

from __future__ import annotations

from classificador_fiscal.config import Config, get_config


class TestConfig:
    def test_valores_padrao(self) -> None:
        config = Config()

        assert "50088393000105" in config.cnpjs_proprios
        assert config.subpasta_notas == "Notas Recebidas"
        assert config.subpasta_comprovantes == "COMPROVANTES"
        assert config.dpi_pdf == 150
        assert config.criar_backup is True
        assert config.modo_interativo is True
        assert len(config.senhas_conhecidas) > 0

    def test_valores_customizados(self) -> None:
        config = Config(
            cnpjs_proprios={"11111111000100"},
            dpi_pdf=300,
            criar_backup=False,
        )

        assert config.cnpjs_proprios == {"11111111000100"}
        assert config.dpi_pdf == 300
        assert config.criar_backup is False

    def test_get_config_retorna_instancia(self) -> None:
        config = get_config()
        assert isinstance(config, Config)

    def test_instancias_independentes(self) -> None:
        c1 = Config()
        c2 = Config()
        c1.cnpjs_proprios.add("99999999000100")
        assert "99999999000100" not in c2.cnpjs_proprios
