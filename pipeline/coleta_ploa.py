"""Projeto de Lei Orçamentária (PLOA) do exercício seguinte, a partir do banco de dados
oficial publicado pela Comissão Mista de Orçamento no portal do Congresso Nacional
("Banco de Dados - Sistema de Consulta a LOA", arquivo Access .mdb).

Uso: python coleta_ploa.py --sondar   (lista tabelas, colunas e amostras)
Requer mdbtools (mdb-tables, mdb-schema, mdb-export).
"""
import csv, io, os, subprocess, sys, tempfile
from comum import baixar

URL = {2027: 'https://www.congressonacional.leg.br/documents/150599582/159576836/PLOA_2027.mdb/097ef6ca-cda2-41a8-98e9-51d1a992da97'}


def mdb(cmd, *a):
    return subprocess.run([cmd, *a], capture_output=True, text=True, check=True).stdout


def baixar_mdb(ano):
    b, h = baixar(URL[ano], timeout=600)
    f = os.path.join(tempfile.gettempdir(), f'PLOA_{ano}.mdb')
    open(f, 'wb').write(b)
    print(f'PLOA {ano}: {len(b)} bytes, base de {h.get("Last-Modified") or h.get("last-modified")}')
    return f, h


def sondar(ano=2027):
    f, _ = baixar_mdb(ano)
    for t in [x for x in mdb('mdb-tables', '-1', f).splitlines() if x.strip()]:
        txt = mdb('mdb-export', f, t)
        rows = list(csv.reader(io.StringIO(txt)))
        print(f'\n=== {t}: {len(rows) - 1} linhas')
        if rows:
            print('colunas:', rows[0])
            for r in rows[1:4]:
                print('  ', r)


if __name__ == '__main__':
    if '--sondar' in sys.argv:
        sondar()
