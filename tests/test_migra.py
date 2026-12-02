"""Testes com SQLite (sempre) e Postgres (se MIGRA_TESTE_PG_URL estiver definida).

    pytest -q
    MIGRA_TESTE_PG_URL=postgresql+psycopg://u:s@localhost/teste pytest -q
"""
import datetime as dt
import os
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text

import migra
from migra import config


@pytest.fixture(autouse=True)
def ambiente(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # sem .env real
    config._env_carregado = ""
    monkeypatch.setenv("ORIG_TIPO", "sqlite")
    monkeypatch.setenv("ORIG_BANCO", str(tmp_path / "origem.db"))
    monkeypatch.setenv("DEST_TIPO", "sqlite")
    monkeypatch.setenv("DEST_BANCO", str(tmp_path / "destino.db"))
    eng = create_engine(f"sqlite:///{tmp_path / 'origem.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE EMP (EMPNO INTEGER NOT NULL, ENAME VARCHAR(20), SAL NUMERIC(10,2), HIREDATE DATE)"))
        c.execute(
            text("INSERT INTO EMP VALUES (:n, :e, :s, :d)"),
            [{"n": i, "e": f"Nome {i}" if i % 7 else None, "s": i * 10.5, "d": "2020-01-01"} for i in range(1, 2501)],
        )
    eng.dispose()
    yield tmp_path
    config.fechar_conexoes()


def contar(perfil, tabela):
    with config.criar_engine(perfil).connect() as c:
        return c.execute(text(f"select count(*) from {tabela}")).scalar()


def test_testar_conexao():
    assert "OK" in migra.testar_conexao("ORIG")


def test_copiar_criando_tabela_em_lotes():
    n = migra.copiar("ORIG", "DEST", tabela_origem="EMP", criar_tabela=True, lote=1000, progresso=False)
    assert n == 2500
    assert contar("DEST", "emp") == 2500
    # truncar + copiar de novo não duplica
    migra.copiar("ORIG", "DEST", tabela_origem="EMP", truncar=True, progresso=False)
    assert contar("DEST", "emp") == 2500


def test_copiar_query_para_outra_tabela():
    with config.criar_engine("DEST").begin() as c:
        c.execute(text("create table emp_10 (empno integer, nome varchar(20))"))
    n = migra.copiar(
        "ORIG", "DEST", "emp_10",
        query="select EMPNO, ENAME as NOME from EMP where EMPNO <= 10",
        progresso=False,
    )
    assert n == 10


def test_coluna_inexistente_da_erro_claro():
    with config.criar_engine("DEST").begin() as c:
        c.execute(text("create table x (a integer)"))
    with pytest.raises(ValueError, match="Colunas inexistentes"):
        migra.copiar("ORIG", "DEST", "x", query="select EMPNO from EMP", progresso=False)


def test_csv_ida_e_volta(ambiente):
    arq = ambiente / "saida" / "emp.csv"
    assert migra.exportar_csv("ORIG", str(arq), tabela="EMP", progresso=False) == 2500
    migra.copiar("ORIG", "DEST", tabela_origem="EMP", criar_tabela=True, progresso=False)
    n = migra.importar_csv("DEST", "emp", str(arq), truncar=True, progresso=False)
    assert n == 2500
    with config.criar_engine("DEST").connect() as c:
        assert c.execute(text("select count(*) from emp where ename is null")).scalar() == 357


def test_csv_pasta_sem_cabecalho(ambiente):
    pasta = ambiente / "dados"
    pasta.mkdir()
    (pasta / "a.csv").write_text("1;um\n2;dois\n", encoding="utf-8")
    (pasta / "b.csv").write_text("3;três\n", encoding="utf-8")
    with config.criar_engine("DEST").begin() as c:
        c.execute(text("create table tb1 (column1 integer, column2 varchar(10))"))
    assert migra.importar_csv("DEST", "TB1", str(pasta), cabecalho=False, progresso=False) == 3


def test_cli(ambiente, capsys):
    from migra.cli import main
    assert main(["copiar", "--origem", "ORIG", "--destino", "DEST", "--tabela", "EMP", "--criar-tabela"]) == 0
    assert main(["testar", "ORIG", "DEST"]) == 0
    assert "OK" in capsys.readouterr().out


@pytest.mark.skipif(not os.getenv("MIGRA_TESTE_PG_URL"), reason="sem Postgres de teste")
def test_postgres_copy(monkeypatch):
    url = os.environ["MIGRA_TESTE_PG_URL"]
    monkeypatch.setenv("PGT_URL", url)
    eng = create_engine(url)
    with eng.begin() as c:
        c.execute(text("drop table if exists emp"))
    eng.dispose()
    n = migra.copiar("ORIG", "PGT", tabela_origem="EMP", criar_tabela=True, lote=1000, progresso=False)
    assert n == 2500
    with config.criar_engine("PGT").connect() as c:
        linha = c.execute(text("select empno, sal, hiredate from emp where empno = 2")).one()
    assert linha == (2, Decimal("21.00"), dt.date(2020, 1, 1))
    # de volta: Postgres -> SQLite (INSERT em lote)
    migra.copiar("PGT", "DEST", tabela_origem="emp", criar_tabela=True, progresso=False)
    assert contar("DEST", "emp") == 2500
