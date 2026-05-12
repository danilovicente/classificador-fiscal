# Classificador Fiscal

Classificador de XMLs fiscais (NF-e e CT-e), conversor de comprovantes JPG para PDF e removedor de senhas de PDFs protegidos.

## Instalacao

```bash
pip install -e .
```

## Uso

```bash
# Classificar XMLs fiscais
classificador-fiscal classificar ./Abril-2026

# Converter comprovantes JPG para PDF
classificador-fiscal converter ./Abril-2026

# Remover senha de PDFs
classificador-fiscal desproteger ./Abril-2026/Notas\ Recebidas/PDF
classificador-fiscal desproteger ./nota.pdf --senha 123456
```

### Opcoes globais

| Flag              | Descricao                                                |
| ----------------- | -------------------------------------------------------- |
| `--sem-backup`    | Nao cria backups (.bak) antes de sobrescrever arquivos   |
| `--nao-interativo`| Nao pede confirmacao interativa (assume "sim" para tudo) |

## Configuracao

Edite os valores padrao em `src/classificador_fiscal/config.py`:

- `cnpjs_proprios`: CNPJs da sua empresa (matriz e filiais)
- `senhas_conhecidas`: Senhas tentadas automaticamente ao desproteger PDFs
- `dpi_pdf`: Resolucao ao converter imagens para PDF

## Desenvolvimento

```bash
pip install -e .
pip install pytest ruff

# Testes
pytest -v

# Lint
ruff check src/ tests/
```

## Estrutura esperada de pastas

```
<pasta-base>/
  Notas Recebidas/
    XML/          ← XMLs fiscais (.xml)
    PDF/          ← PDFs correspondentes (.pdf)
  COMPROVANTES/   ← Comprovantes em JPG/JPEG
```
