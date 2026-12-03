# Guia de uso

Este guia mostra, passo a passo, como usar a ferramenta para levar dados de um banco para outro. Não é preciso conhecer o código. Se você só quer a referência rápida dos comandos, veja o [README](../README.md).

## Sumário

1. [O que a ferramenta faz](#1-o-que-a-ferramenta-faz)
2. [Preparar o ambiente (uma vez só)](#2-preparar-o-ambiente-uma-vez-só)
3. [Cadastrar os servidores no `.env`](#3-cadastrar-os-servidores-no-env)
4. [Testar as conexões](#4-testar-as-conexões)
5. [Copiar dados entre bancos](#5-copiar-dados-entre-bancos)
6. [Trabalhar com arquivos CSV](#6-trabalhar-com-arquivos-csv)
7. [Usar pelo notebook Jupyter](#7-usar-pelo-notebook-jupyter)
8. [Boas práticas](#8-boas-práticas)
9. [Problemas comuns](#9-problemas-comuns)

---

## 1. O que a ferramenta faz

- **Copia uma tabela inteira**, ou o resultado de um `SELECT`, de um servidor para outro: Oracle ↔ PostgreSQL ↔ MySQL, em qualquer combinação.
- **Exporta** uma tabela ou consulta para um arquivo CSV.
- **Importa** um arquivo CSV, ou uma pasta cheia deles, para uma tabela.

Ela lê e grava em **lotes** (10 mil linhas por vez, por padrão), então aguenta tabelas grandes sem estourar a memória. A cada lote gravado é feito um commit, e uma barra mostra o andamento.

## 2. Preparar o ambiente (uma vez só)

Você precisa do **Python 3.9 ou mais novo**. Para conferir, rode no Terminal:

```bash
python3 --version
```

Depois, dentro da pasta do projeto:

```bash
cd ~/Documents/workspace/export_import_data

python3 -m venv .venv            # cria um ambiente isolado só para este projeto
source .venv/bin/activate        # ativa o ambiente (repita sempre que abrir um Terminal novo)
pip install -r requirements.txt  # instala as dependências
```

Quando o ambiente está ativo, aparece `(.venv)` no começo da linha do Terminal.

> **Oracle:** não é preciso instalar o Oracle Instant Client. A biblioteca `python-oracledb` conecta direto. As exceções são Oracle **anterior à versão 12.1** e servidores que exigem **criptografia de rede**: nesses casos instale o Instant Client e informe o caminho em `ORACLE_CLIENT_LIB` no `.env` (veja a seção 9).

## 3. Cadastrar os servidores no `.env`

Usuários e senhas **nunca** ficam no código. Eles ficam no arquivo `.env`, que o git ignora (não vai para o repositório).

Crie o seu a partir do modelo:

```bash
cp .env.example .env
```

Abra o `.env` num editor. Cada servidor é um **perfil**, identificado por um prefixo que você escolhe (por exemplo `ORA_PROD`, `PG_DW`, `MY_SITE`). Todas as linhas de um mesmo servidor começam com o mesmo prefixo.

### Oracle

```ini
ORA_PROD_TIPO=oracle
ORA_PROD_HOST=oracle.empresa.com.br
ORA_PROD_PORTA=1521
ORA_PROD_SERVICE=ORCLPDB       # use ORA_PROD_SID=ORCL se o seu banco usa SID
ORA_PROD_USUARIO=meu_usuario
ORA_PROD_SENHA=minha_senha
```

> **SERVICE ou SID?** Se no SQL Developer você conecta por "Nome do serviço", use `SERVICE`. Se for por "SID", use `SID`.

### PostgreSQL

```ini
PG_DW_TIPO=postgres
PG_DW_HOST=pg.empresa.com.br
PG_DW_PORTA=5432
PG_DW_BANCO=dw
PG_DW_USUARIO=meu_usuario
PG_DW_SENHA=minha_senha
```

### MySQL / MariaDB

```ini
MY_SITE_TIPO=mysql
MY_SITE_HOST=mysql.empresa.com.br
MY_SITE_PORTA=3306
MY_SITE_BANCO=site
MY_SITE_USUARIO=meu_usuario
MY_SITE_SENHA=minha_senha
```

Dicas:

- A senha pode ter qualquer caractere (`@`, `#`, `/` ...). Não é preciso escapar nada.
- Não coloque espaços em volta do `=`.
- Você pode ter quantos perfis quiser no mesmo arquivo.

### Comandos ao conectar (opcional)

Se você precisa rodar algo sempre que conecta, por exemplo ativar uma role que não é padrão do seu usuário, use `PREFIXO_INIT_SQL`. Os comandos rodam em toda conexão nova, antes de qualquer consulta:

```ini
ORA_DEV_INIT_SQL=SET ROLE DBA
```

Para mais de um comando, separe com `;`, por exemplo `SET ROLE DBA; ALTER SESSION SET NLS_DATE_FORMAT='YYYY-MM-DD'`. Funciona em qualquer banco. No Postgres, por exemplo: `PG_DW_INIT_SQL=SET search_path TO staging`.

> No Oracle, `SET ROLE X` ativa **só** a role X e desliga as outras da sessão. Se precisar de todas, use `SET ROLE ALL`.

## 4. Testar as conexões

Antes de copiar qualquer coisa, confirme que todos os servidores respondem:

```bash
python -m migra perfis    # lista os perfis que encontrou no .env
python -m migra testar    # conecta em cada um
```

Saída esperada:

```
ORA_PROD: OK (oracle 19.0.0.0.0)
PG_DW: OK (postgresql 16.4)
```

Para testar só um perfil: `python -m migra testar ORA_PROD`.

## 5. Copiar dados entre bancos

### 5.1 Copiar uma tabela inteira

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela EMP
```

Isso lê todas as linhas de `EMP` no Oracle e grava na tabela `emp` do Postgres. **A tabela precisa existir no destino**, a menos que você use `--criar-tabela`.

### 5.2 Criar a tabela no destino automaticamente

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela EMP --criar-tabela
```

Se a tabela ainda não existe no destino, ela é criada com as mesmas colunas e tipos equivalentes. Se já existe, nada muda nela.

> A tabela criada tem só colunas, tipos e NOT NULL. **Chaves primárias, índices e valores padrão não são copiados.** Para tabelas definitivas, prefira criá-las você mesmo com o DDL certo.

### 5.3 Substituir os dados do destino

Por padrão as linhas são **acrescentadas** ao que já existe. Para esvaziar a tabela de destino antes da cópia:

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela EMP --truncar
```

> ⚠️ `--truncar` apaga **todos** os dados da tabela de destino. Confira duas vezes o perfil de destino.

### 5.4 Copiar só parte dos dados (com um SELECT)

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW \
    --query "select empno, ename, sal from emp where deptno = 10" \
    --tabela-destino emp_depto_10
```

Para consultas grandes, salve o SQL num arquivo e use `--arquivo-sql`:

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW \
    --arquivo-sql consultas/vendas_2024.sql --tabela-destino vendas_2024
```

**Como as colunas são casadas:** pelo **nome**, sem diferenciar maiúsculas e minúsculas. A ordem das colunas não importa. Se o nome for diferente no destino, use um apelido no SELECT: `select ename as nome from emp`.

### 5.5 Tabelas em outro schema

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW \
    --tabela CLIENTES --schema-origem VENDAS --schema-destino staging
```

### 5.6 Ajustar o tamanho do lote

```bash
python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela VENDAS --lote 50000
```

Lotes maiores costumam ser mais rápidos, mas usam mais memória. Para tabelas com colunas muito largas (CLOBs, textos grandes), use lotes menores, como 1000.

## 6. Trabalhar com arquivos CSV

O separador padrão é `;` e a codificação é UTF-8.

### Exportar

```bash
python -m migra exportar-csv --perfil ORA_PROD --tabela EMP --arquivo saida/emp.csv
python -m migra exportar-csv --perfil ORA_PROD --query "select * from emp where deptno = 10" --arquivo saida/depto10.csv
```

### Importar um arquivo

```bash
python -m migra importar-csv --perfil PG_DW --tabela emp --caminho saida/emp.csv
```

A primeira linha do arquivo deve ter os nomes das colunas.

### Importar uma pasta inteira, sem cabeçalho

```bash
python -m migra importar-csv --perfil PG_DW --tabela tb1 --caminho dados/ --sem-cabecalho
```

Sem cabeçalho, os valores entram nas colunas da tabela **na ordem em que foram criadas**. Para escolher as colunas:

```bash
python -m migra importar-csv --perfil PG_DW --tabela tb1 --caminho dados/ \
    --sem-cabecalho --colunas column1,column2
```

Outras opções: `--sep ","` (outro separador), `--encoding latin-1` (arquivos antigos do Windows), `--padrao "*.txt"` (outro tipo de arquivo na pasta), `--truncar`.

**Formatos aceitos na importação:**

| Tipo da coluna | Exemplo no CSV |
|---|---|
| Número inteiro | `42` |
| Número decimal | `10.50` ou `10,50` |
| Data | `2024-05-01` |
| Data e hora | `2024-05-01 13:45:00` |
| Vazio | (nada entre os separadores) vira `NULL` |

> Números com separador de milhar (`1.234,56`) e datas no formato brasileiro (`01/05/2024`) **não** são convertidos. Ajuste o arquivo ou importe numa coluna de texto.

## 7. Usar pelo notebook Jupyter

O notebook é útil para olhar os dados antes de copiar e para rodar passo a passo.

```bash
pip install -r requirements-dev.txt   # instala Jupyter e pandas (uma vez só)
jupyter lab
```

Abra `notebooks/migra.ipynb`. Na seção 2 do notebook, ajuste `ORIGEM` e `DESTINO` para os seus perfis e rode as células em ordem. As funções são as mesmas da linha de comando:

```python
import migra

migra.testar_conexao("ORA_PROD")
migra.copiar("ORA_PROD", "PG_DW", tabela_origem="EMP", criar_tabela=True, truncar=True)
migra.copiar("ORA_PROD", "PG_DW", "emp_10", query="select * from emp where deptno = 10")
migra.exportar_csv("ORA_PROD", "saida/emp.csv", tabela="EMP")
migra.importar_csv("PG_DW", "emp", "saida/emp.csv")
```

## 8. Boas práticas

- **Teste primeiro com uma tabela pequena**, ou com um `--query` que traga poucas linhas, antes de copiar tabelas grandes.
- **Confira as contagens** depois da cópia (`select count(*)` nos dois lados). A ferramenta mostra no fim quantas linhas gravou.
- **Cuidado com `--truncar` em produção.** Use nomes de perfil que deixem claro o ambiente (`PG_PROD`, `PG_HML`).
- **Nunca faça commit do `.env`.** Ele já está no `.gitignore`. Compartilhe só o `.env.example`, sem senhas.
- Se uma cópia falhar no meio, os lotes anteriores **já foram gravados** (há um commit por lote). Rode de novo com `--truncar` para recomeçar do zero.

## 9. Problemas comuns

| Mensagem | O que fazer |
|---|---|
| `Perfil 'X' não encontrado ou com X_TIPO inválido` | O prefixo no comando não bate com o `.env`, ou falta a linha `X_TIPO`. Rode `python -m migra perfis`. |
| `Nenhum perfil encontrado no .env` | Rode o comando de dentro da pasta do projeto ou passe `--env caminho/do/.env`. |
| `ModuleNotFoundError: No module named 'migra'` | Rode a partir da raiz do projeto e com a venv ativada (`source .venv/bin/activate`). |
| `Colunas inexistentes em ...` | Alguma coluna do SELECT não existe na tabela de destino. Use apelidos (`as nome_no_destino`) ou crie a coluna. |
| `NoSuchTableError` | A tabela não existe (ou está em outro schema). Use `--criar-tabela` ou `--schema-destino`. |
| `DPY-3010` / `DPY-3015` (Oracle antigo) | O Oracle é anterior à 12.1. Instale o Instant Client e defina `ORACLE_CLIENT_LIB=/caminho/do/instantclient` no `.env`. |
| `ORA-12514` | O `SERVICE` está errado. Confira o nome do serviço, ou troque para `SID`. |
| `ORA-01017` | Usuário ou senha incorretos. |
| `DPY-4011` logo ao conectar, sem Instant Client | O servidor exige criptografia de rede, que o modo thin não suporta. Instale o Instant Client e defina `ORACLE_CLIENT_LIB` no `.env`. |
| `ORA-03135: connection lost contact` com Instant Client | Alguns servidores derrubam a sessão quando recebem a chamada de commit/rollback do client. O migra já contorna isso enviando `COMMIT`/`ROLLBACK` como comandos SQL. Se acontecer em outra ferramenta, teste um Instant Client 19 ou 21. |
| `password authentication failed` (Postgres) | Usuário ou senha incorretos, ou o servidor não aceita conexões da sua máquina (`pg_hba.conf`). |
| Caracteres acentuados errados no CSV | O arquivo não está em UTF-8. Use `--encoding latin-1`. |

---

Autor: Robson Aristóteles Campos de Souza · Licença [MIT](../LICENSE)
