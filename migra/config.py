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
import warnings
from pathlib import Path
from typing import Dict, List, Optional, Union

from dotenv import dotenv_values, find_dotenv, load_dotenv
from sqlalchemy import create_engine, event, literal, select
from sqlalchemy.engine import URL, Engine, make_url

DRIVERS = {
    "oracle": "oracle+oracledb",
    "postgres": "postgresql+psycopg",
    "postgresql": "postgresql+psycopg",
    "mysql": "mysql+pymysql",
    "mariadb": "mysql+pymysql",
    "sqlite": "sqlite",
}

RAIZ_PROJETO = Path(__file__).resolve().parent.parent

_env_carregado: Optional[str] = None
_engines: Dict[str, Engine] = {}


def carregar_env(caminho: Optional[str] = None) -> Optional[str]:
    """Carrega o .env e devolve o caminho dele (ou None se não achar).

    Procura a partir da pasta atual, subindo diretórios, e depois na raiz do
    projeto (onde fica o pacote migra), então funciona tanto pela linha de
    comando quanto pelo notebook em notebooks/.
    Variáveis já definidas no ambiente têm prioridade sobre o arquivo.
    """
    global _env_carregado
    if _env_carregado is not None and caminho is None:
        return _env_carregado or None
    arquivo = caminho or find_dotenv(usecwd=True)
    if not arquivo and (RAIZ_PROJETO / ".env").is_file():
        arquivo = str(RAIZ_PROJETO / ".env")
    if arquivo:
        load_dotenv(arquivo, override=False)
    else:
        warnings.warn(
            f"Arquivo .env não encontrado (procurado a partir de {os.getcwd()} "
            f"e em {RAIZ_PROJETO}). Copie o .env.example para .env.",
            stacklevel=2,
        )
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
    if lib:  # modo thick: Oracle < 12.1 ou servidor com criptografia de rede (NNE)
        return {"thick_mode": {"lib_dir": lib}}
    return {}


def _ajustar_oracle(engine: Engine) -> None:
    """Commit e rollback como comandos SQL, e só quando há transação aberta.

    Alguns servidores (visto com Instant Client 23 + Oracle 19 com criptografia
    de rede) derrubam a sessão (ORA-03135) quando recebem a chamada de
    commit/rollback "solta" do client. O comando SQL COMMIT/ROLLBACK tem o
    mesmo efeito e funciona em qualquer ambiente.
    """
    dialeto = engine.dialect

    def _executar(dbapi_conn, sql: str) -> None:
        if not getattr(dbapi_conn, "transaction_in_progress", True):
            return
        with dbapi_conn.cursor() as cur:
            cur.execute(sql)

    dialeto.do_commit = lambda dbapi_conn: _executar(dbapi_conn, "COMMIT")
    dialeto.do_rollback = lambda dbapi_conn: _executar(dbapi_conn, "ROLLBACK")


def _instalar_init_sql(engine: Engine, init_sql: str) -> None:
    """Executa os comandos de <PERFIL>_INIT_SQL em toda conexão nova.

    Roda antes de qualquer outra consulta (inclusive as do próprio
    SQLAlchemy). Vários comandos podem ser separados por ";".
    """
    comandos = [c.strip() for c in init_sql.split(";") if c.strip()]
    if not comandos:
        return
    oracle = engine.dialect.name == "oracle"

    @event.listens_for(engine, "connect", insert=True)
    def _ao_conectar(dbapi_conn, _registro):
        cur = dbapi_conn.cursor()
        try:
            for comando in comandos:
                cur.execute(comando)
        finally:
            cur.close()
        if oracle:
            if getattr(dbapi_conn, "transaction_in_progress", False):
                with dbapi_conn.cursor() as c:
                    c.execute("COMMIT")
        else:
            dbapi_conn.commit()  # efetiva SETs feitos dentro de transação


def criar_engine(perfil: str) -> Engine:
    """Engine SQLAlchemy do perfil (reaproveitada entre chamadas)."""
    chave = perfil.upper()
    if chave not in _engines:
        url = url_do_perfil(perfil)
        extra: Dict[str, object] = {}
        oracle = make_url(url).get_backend_name() == "oracle"
        if oracle:
            extra.update(_preparar_oracle())
        engine = create_engine(url, pool_pre_ping=True, **extra)
        if oracle:
            _ajustar_oracle(engine)
        init_sql = os.getenv(f"{chave}_INIT_SQL")
        if init_sql:
            _instalar_init_sql(engine, init_sql)
        _engines[chave] = engine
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
