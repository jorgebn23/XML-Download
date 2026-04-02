# Dados gerados

Arquivos desta pasta sao gerados a partir das fontes oficiais e servem como apoio para carga do banco.

- `ncm_normalized.csv`: tabela de NCM normalizada no formato da tabela `fiscal_mvp.fiscal_ncm`
- `load_ncm.sql`: script de carga idempotente para `psql`
- `pis_cofins_exceptions.csv`: base inicial para importacao futura de excecoes de `PIS/COFINS`

Para regenerar:

```bash
python fiscal_mvp/import_ncm.py
```

Para carregar a NCM via `psql`:

```bash
psql -h 127.0.0.1 -p 5434 -U postgres -d sefaz_fiscal_mvp -f fiscal_mvp/data/load_ncm.sql
```
