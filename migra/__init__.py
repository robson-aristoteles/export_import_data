"""migra: copia dados entre bancos (Oracle, Postgres, MySQL) e arquivos CSV.

Autor: Robson Aristóteles Campos de Souza
Licença: MIT
"""

__author__ = "Robson Aristóteles Campos de Souza"
__license__ = "MIT"
__version__ = "2.0.0"

from .arquivos import exportar_csv, importar_csv
from .config import (
    carregar_env,
    criar_engine,
    fechar_conexoes,
    listar_perfis,
    testar_conexao,
)
from .copia import copiar, criar_tabela_destino

__all__ = [
    "carregar_env",
    "copiar",
    "criar_engine",
    "criar_tabela_destino",
    "exportar_csv",
    "fechar_conexoes",
    "importar_csv",
    "listar_perfis",
    "testar_conexao",
]
