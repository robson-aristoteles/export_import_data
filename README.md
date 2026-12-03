# export_import_data

Ferramenta para copiar dados entre servidores de banco (Oracle, PostgreSQL, MySQL) e entre banco e arquivos CSV. Funciona pela linha de comando ou por um notebook Jupyter, e as credenciais ficam num arquivo `.env`.

**Primeira vez usando?** Leia o [Guia de uso](docs/guia-de-uso.md), que explica passo a passo.

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt          # para usar o notebook e rodar os testes: requirements-dev.txt
cp .env.example .env                     # e preencha com os seus servidores
```

O Oracle usa o `python-oracledb` em modo thin, que **não precisa do Instant Client**. Para Oracle anterior à 12.1 ou servidores que exigem criptografia de rede, defina `ORACLE_CLIENT_LIB` no `.env` (modo thick).

Cada perfil aceita também `PREFIXO_INIT_SQL`, com comandos executados em toda conexão nova (por exemplo `ORA_DEV_INIT_SQL=SET ROLE DBA`).

## Perfis no `.env`

Cada servidor é um perfil, identificado por um prefixo:

```ini
ORA_PROD_TIPO=oracle          # oracle | postgres | mysql | sqlite
ORA_PROD_HOST=host.com.br
ORA_PROD_PORTA=1521
ORA_PROD_SERVICE=adm          # ou ORA_PROD_SID=adm
ORA_PROD_USUARIO=usuario
ORA_PROD_SENHA=senha

PG_DW_TIPO=postgres
PG_DW_HOST=localhost
PG_DW_BANCO=dw
PG_DW_USUARIO=usuario
PG_DW_SENHA=senha
```

Também é possível usar uma URL SQLAlchemy num só campo: `PG_DW_URL=postgresql+psycopg://usuario:senha@host:5432/dw`.

## Linha de comando

```bash
python -m migra perfis                                  # lista os perfis do .env
python -m migra testar                                  # testa a conexão de todos os perfis

# tabela inteira, criando no destino se não existir e esvaziando antes
python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela EMP --criar-tabela --truncar

# resultado de uma query (ou --arquivo-sql consulta.sql)
python -m migra copiar --origem ORA_PROD --destino PG_DW \
    --query "select empno, ename from emp where deptno = 10" --tabela-destino emp_10

# CSV
python -m migra exportar-csv --perfil ORA_PROD --tabela EMP --arquivo saida/emp.csv
python -m migra importar-csv --perfil PG_DW --tabela tb1 --caminho dados/ --sem-cabecalho
```

Opções úteis: `--lote 50000` (linhas por lote/commit, padrão 10000), `--schema-origem` e `--schema-destino`, `--sep` e `--encoding` para CSV.

## Notebook

Abra `notebooks/migra.ipynb` (`jupyter lab`). Ele usa as mesmas funções:

```python
import migra
migra.copiar("ORA_PROD", "PG_DW", tabela_origem="EMP", criar_tabela=True, truncar=True)
```

## Como funciona

- A origem é lida em streaming (`yield_per`), então tabelas grandes não precisam caber na memória.
- No destino Postgres a gravação usa `COPY ... FROM STDIN`. Nos demais bancos usa `INSERT` com `executemany`. Há um commit por lote.
- As colunas do SELECT são casadas pelo nome (sem diferenciar maiúsculas) com as da tabela de destino, então a ordem das colunas não importa.
- Nomes todos em maiúsculas ou minúsculas são tratados sem aspas, então `EMP` no Oracle corresponde a `emp` no Postgres.
- `--criar-tabela` copia só colunas, tipos e NOT NULL. Chaves, índices e defaults não são copiados.
- Na importação de CSV os valores são convertidos para o tipo de cada coluna, com datas em formato ISO (`2024-05-01` ou `2024-05-01 13:45:00`).

## Testes

```bash
pip install -r requirements-dev.txt
pytest -q                                               # usa SQLite
MIGRA_TESTE_PG_URL=postgresql+psycopg://u:s@localhost/teste pytest -q   # inclui Postgres
```

O script original de 2017 está em `legado/main_2017.py` só como referência.

## Autor e licença

Criado por **Robson Aristóteles Campos de Souza**. Distribuído sob a [licença MIT](LICENSE).
