"""Linha de comando: python -m migra <comando> ...

Exemplos:
    python -m migra perfis
    python -m migra testar ORA_PROD PG_DW
    python -m migra copiar --origem ORA_PROD --destino PG_DW --tabela EMP --truncar
    python -m migra copiar --origem ORA_PROD --destino PG_DW \\
        --query "select empno, ename from emp where deptno = 10" --tabela-destino emp_10
    python -m migra exportar-csv --perfil ORA_PROD --tabela EMP --arquivo saida/emp.csv
    python -m migra importar-csv --perfil PG_DW --tabela tb1 --caminho dados/ --sem-cabecalho
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import arquivos, config, copia


def _query(args) -> Optional[str]:
    if getattr(args, "arquivo_sql", None):
        return Path(args.arquivo_sql).read_text(encoding="utf-8").strip().rstrip(";")
    return getattr(args, "query", None)


def _montar_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="migra", description="Copia dados entre bancos de dados.")
    p.add_argument("--env", help="caminho do arquivo .env (padrão: procura a partir da pasta atual)")
    sub = p.add_subparsers(dest="comando", required=True)

    sub.add_parser("perfis", help="lista os perfis declarados no .env")

    t = sub.add_parser("testar", help="testa a conexão com um ou mais perfis")
    t.add_argument("perfis", nargs="*", help="perfis (padrão: todos)")

    c = sub.add_parser("copiar", help="copia uma tabela ou query entre perfis")
    c.add_argument("--origem", required=True)
    c.add_argument("--destino", required=True)
    fonte = c.add_mutually_exclusive_group(required=True)
    fonte.add_argument("--tabela", help="tabela de origem")
    fonte.add_argument("--query", help="SELECT a executar na origem")
    fonte.add_argument("--arquivo-sql", help="arquivo .sql com o SELECT")
    c.add_argument("--tabela-destino", help="padrão: o mesmo nome da tabela de origem")
    c.add_argument("--schema-origem")
    c.add_argument("--schema-destino")
    c.add_argument("--lote", type=int, default=copia.LOTE_PADRAO)
    c.add_argument("--truncar", action="store_true", help="esvazia o destino antes de copiar")
    c.add_argument("--criar-tabela", action="store_true", help="cria a tabela no destino se não existir")

    e = sub.add_parser("exportar-csv", help="exporta tabela ou query para CSV")
    e.add_argument("--perfil", required=True)
    fe = e.add_mutually_exclusive_group(required=True)
    fe.add_argument("--tabela")
    fe.add_argument("--query")
    fe.add_argument("--arquivo-sql")
    e.add_argument("--schema")
    e.add_argument("--arquivo", required=True, help="CSV de saída")
    e.add_argument("--sep", default=";")
    e.add_argument("--sem-cabecalho", action="store_true")
    e.add_argument("--encoding", default="utf-8")

    i = sub.add_parser("importar-csv", help="importa CSV (arquivo ou pasta) para uma tabela")
    i.add_argument("--perfil", required=True)
    i.add_argument("--tabela", required=True)
    i.add_argument("--caminho", required=True, help="arquivo ou pasta")
    i.add_argument("--schema")
    i.add_argument("--sep", default=";")
    i.add_argument("--sem-cabecalho", action="store_true")
    i.add_argument("--colunas", help="colunas separadas por vírgula (quando não há cabeçalho)")
    i.add_argument("--padrao", default="*.csv", help="filtro de arquivos quando --caminho é pasta")
    i.add_argument("--encoding", default="utf-8")
    i.add_argument("--truncar", action="store_true")
    i.add_argument("--lote", type=int, default=copia.LOTE_PADRAO)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _montar_parser().parse_args(argv)
    config.carregar_env(args.env)
    try:
        if args.comando == "perfis":
            perfis = config.listar_perfis()
            print("\n".join(perfis) if perfis else "Nenhum perfil encontrado no .env.")
        elif args.comando == "testar":
            falhou = False
            for perfil in args.perfis or config.listar_perfis():
                try:
                    print(config.testar_conexao(perfil))
                except Exception as erro:  # noqa: BLE001
                    falhou = True
                    print(f"{perfil}: FALHOU ({erro})")
            return 1 if falhou else 0
        elif args.comando == "copiar":
            copia.copiar(
                args.origem,
                args.destino,
                args.tabela_destino,
                tabela_origem=args.tabela,
                query=_query(args),
                schema_origem=args.schema_origem,
                schema_destino=args.schema_destino,
                lote=args.lote,
                truncar=args.truncar,
                criar_tabela=args.criar_tabela,
            )
        elif args.comando == "exportar-csv":
            n = arquivos.exportar_csv(
                args.perfil,
                args.arquivo,
                tabela=args.tabela,
                query=_query(args),
                schema=args.schema,
                sep=args.sep,
                cabecalho=not args.sem_cabecalho,
                encoding=args.encoding,
            )
            print(f"{n} linhas exportadas para {args.arquivo}")
        elif args.comando == "importar-csv":
            n = arquivos.importar_csv(
                args.perfil,
                args.tabela,
                args.caminho,
                schema=args.schema,
                sep=args.sep,
                cabecalho=not args.sem_cabecalho,
                colunas=[c.strip() for c in args.colunas.split(",")] if args.colunas else None,
                padrao=args.padrao,
                encoding=args.encoding,
                truncar=args.truncar,
                lote=args.lote,
            )
            print(f"{n} linhas importadas no total")
    except Exception as erro:  # noqa: BLE001
        print(f"Erro: {erro}", file=sys.stderr)
        return 1
    finally:
        config.fechar_conexoes()
    return 0
