"""Exportação para CSV e importação de CSV para o banco (em lote)."""
from __future__ import annotations

import csv
import time
from itertools import islice
from pathlib import Path
from typing import Iterator, List, Optional, Sequence

from sqlalchemy import select, text
from tqdm.auto import tqdm

from .config import criar_engine
from .copia import LOTE_PADRAO
from .gravador import Gravador, refletir_tabela


def exportar_csv(
    perfil: str,
    arquivo: str,
    *,
    tabela: Optional[str] = None,
    query: Optional[str] = None,
    schema: Optional[str] = None,
    sep: str = ";",
    cabecalho: bool = True,
    encoding: str = "utf-8",
    lote: int = LOTE_PADRAO,
    progresso: bool = True,
) -> int:
    """Grava o resultado de uma tabela ou query num arquivo CSV."""
    if bool(tabela) == bool(query):
        raise ValueError("Informe tabela OU query (apenas um).")
    engine = criar_engine(perfil)
    consulta = text(query) if query else select(refletir_tabela(engine, tabela, schema))
    total = 0
    Path(arquivo).parent.mkdir(parents=True, exist_ok=True)
    with engine.connect() as conn, open(arquivo, "w", newline="", encoding=encoding) as f:
        resultado = conn.execution_options(stream_results=True, yield_per=lote).execute(consulta)
        escritor = csv.writer(f, delimiter=sep)
        if cabecalho:
            escritor.writerow(resultado.keys())
        barra = tqdm(desc=f"{perfil} -> {arquivo}", unit=" linhas", disable=not progresso)
        for parte in resultado.partitions():
            escritor.writerows(parte)
            total += len(parte)
            barra.update(len(parte))
        barra.close()
    return total


def _arquivos(caminho: str, padrao: str) -> List[Path]:
    p = Path(caminho)
    if p.is_dir():
        return sorted(x for x in p.glob(padrao) if x.is_file())
    return [p]


def _blocos(iteravel: Iterator, tamanho: int) -> Iterator[list]:
    while True:
        bloco = list(islice(iteravel, tamanho))
        if not bloco:
            return
        yield bloco


def importar_csv(
    perfil: str,
    tabela: str,
    caminho: str,
    *,
    schema: Optional[str] = None,
    sep: str = ";",
    cabecalho: bool = True,
    colunas: Optional[Sequence[str]] = None,
    padrao: str = "*.csv",
    encoding: str = "utf-8",
    vazio_como_nulo: bool = True,
    truncar: bool = False,
    lote: int = LOTE_PADRAO,
    progresso: bool = True,
) -> int:
    """Importa um arquivo CSV, ou todos os arquivos de uma pasta, para a tabela.

    Colunas: as do cabeçalho; ou as informadas em `colunas`; ou, sem cabeçalho,
    as primeiras colunas da tabela na ordem em que foram criadas.
    """
    engine = criar_engine(perfil)
    total = 0
    truncado = False
    for arquivo in _arquivos(caminho, padrao):
        inicio = time.time()
        tamanho_mb = arquivo.stat().st_size / 1024 / 1024
        if progresso:
            print(f"Importando '{arquivo.name}' ({tamanho_mb:.2f} MB)")
        with open(arquivo, newline="", encoding=encoding) as f:
            leitor = csv.reader(f, delimiter=sep)
            if cabecalho:
                cols = next(leitor, None)
                if cols is None:
                    continue
                cols = [c.strip() for c in cols]
            else:
                cols = list(colunas) if colunas else None
            if vazio_como_nulo:
                leitor = ([v if v != "" else None for v in linha] for linha in leitor)
            linhas = iter(leitor)
            if cols is None:
                primeira = next(linhas, None)
                if primeira is None:
                    continue
                todas = [c.name for c in refletir_tabela(engine, tabela, schema).columns]
                cols = todas[: len(primeira)]
                linhas = _encadear(primeira, linhas)
            with Gravador(engine, tabela, cols, schema, converter_texto=True) as gravador:
                if truncar and not truncado:
                    gravador.truncar()
                    truncado = True
                barra = tqdm(desc=arquivo.name, unit=" linhas", disable=not progresso)
                n_arquivo = 0
                for bloco in _blocos(linhas, lote):
                    n = gravador.gravar(bloco)
                    n_arquivo += n
                    barra.update(n)
                barra.close()
        total += n_arquivo
        if progresso:
            print(f"Fim '{arquivo.name}': {n_arquivo} linhas em {time.time() - inicio:.1f}s")
    return total


def _encadear(primeira, resto):
    yield primeira
    yield from resto
