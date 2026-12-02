"""Leitura do .env e criação das conexões (engines SQLAlchemy) por perfil.

Cada servidor é um "perfil" no .env. Duas formas de declarar:

    # Forma 1: campos separados (recomendado, a senha pode ter qualquer caractere)
    ORA_PROD_TIPO=oracle
    ORA_PROD_HOST=host.com.br
    ORA_PROD_PORTA=1521
    ORA_PROD_SERVICE=adm        # ou ORA_PROD_SID=adm
    ORA_PROD_USUARIO=usuario
    ORA_PROD_SENHA=senha

    # Forma 2: URL SQLAlchemy completa
    PG_DW_URL=postgresql+psycopg://usuario:senha@host:5432/banco
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Union

from dotenv import dotenv_values, find_dotenv, load_dotenv
from sqlalchemy import create_engine, literal, select
from sqlalchemy.engine import URL, Engine, make_url

DRIVERS = {
    "oracle": "oracle+oracledb",
    "postgres": "postgresql+psycopg",
    "postgresql": "postgresql+psycopg",
    "mysql": "mysql+pymysql",
    "mariadb": "mysql+pymysql",
    "sqlite": "sqlite",
}

_env_carregado: Optional[str] = None
_engines: Dict[str, Engine] = {}


def carregar_env(caminho: Optional[str] = None) -> Optional[str]:
    """Carrega o .env (procura a partir da pasta atual, subindo diretórios).

    Variáveis já definidas no ambiente têm prioridade sobre o arquivo.
    """
    global _env_carregado
    if _env_carregado is not None and caminho is None:
        return _env_carregado
    arquivo = caminho or find_dotenv(usecwd=True)
    if arquivo:
        load_dotenv(arquivo, override=False)
    _env_carregado = arquivo or ""
    return arquivo or None


def listar_perfis() -> List[str]:
    """Perfis declarados no .env (pelas chaves *_TIPO ou *_URL)."""
    arquivo = carregar_env()
    if not arquivo:
        return []
    perfis = []
    for chave in dotenv_values(arquivo):
        for sufixo in ("_TIPO", "_URL"):
            if chave.endswith(sufixo):
                nome = chave[: -len(sufixo)]
                if nome and nome not in perfis:
                    perfis.append(nome)
    return perfis


def url_do_perfil(perfil: str) -> Union[URL, str]:
    carregar_env()
    p = perfil.upper()

    def v(campo: str) -> Optional[str]:
        valor = os.getenv(f"{p}_{campo}")
        return valor if valor not in (None, "") else None

    if v("URL"):
        return v("URL")

    tipo = (v("TIPO") or "").lower()
    if tipo not in DRIVERS:
        raise ValueError(
            f"Perfil '{perfil}' não encontrado ou com {p}_TIPO inválido. "
            f"Use um destes tipos: {', '.join(sorted(set(DRIVERS)))}."
        )
    if tipo == "sqlite":
        return URL.create("sqlite", database=v("BANCO"))

    query: Dict[str, str] = {}
    database = v("BANCO")
    if tipo == "oracle":
        if v("SERVICE"):
            query["service_name"] = v("SERVICE")
            database = None
        elif v("SID"):
            database = v("SID")

    return URL.create(
        DRIVERS[tipo],
        username=v("USUARIO"),
        password=v("SENHA"),
        host=v("HOST"),
        port=int(v("PORTA")) if v("PORTA") else None,
        database=database,
        query=query,
    )


def _preparar_oracle() -> Dict[str, object]:
    """Ajustes globais do python-oracledb e, se pedido, modo thick."""
    import oracledb

    oracledb.defaults.arraysize = 5000      # busca linhas em blocos maiores
    oracledb.defaults.fetch_lobs = False    # CLOB/BLOB chegam como str/bytes
    lib = os.getenv("ORACLE_CLIENT_LIB")
    if lib:  # necessário só para Oracle anterior à 12.1 (modo thick)
        return {"thick_mode": {"lib_dir": lib}}
    return {}


def criar_engine(perfil: str) -> Engine:
    """Engine SQLAlchemy do perfil (reaproveitada entre chamadas)."""
    chave = perfil.upper()
    if chave not in _engines:
        url = url_do_perfil(perfil)
        extra: Dict[str, object] = {}
        if make_url(url).get_backend_name() == "oracle":
            extra.update(_preparar_oracle())
        _engines[chave] = create_engine(url, pool_pre_ping=True, **extra)
    return _engines[chave]


def testar_conexao(perfil: str) -> str:
    """Conecta, roda um SELECT 1 e devolve uma descrição do servidor."""
    engine = criar_engine(perfil)
    with engine.connect() as conn:
        conn.execute(select(literal(1))).scalar()
        versao = engine.dialect.server_version_info
    versao_txt = ".".join(str(x) for x in versao) if versao else "?"
    return f"{perfil}: OK ({engine.dialect.name} {versao_txt})"


def fechar_conexoes() -> None:
    for engine in _engines.values():
        engine.dispose()
    _engines.clear()
