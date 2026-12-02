"""Projeto de Lei Orçamentária Anual (PLOA) do exercício seguinte, a partir do banco de dados
oficial publicado pela Comissão Mista de Orçamento no portal do Congresso Nacional
("Banco de Dados - Sistema de Consulta a LOA", arquivo Access .mdb).

Grava, no mesmo formato da coleta do SIOP, só com os valores propostos (sem execução):
  raw/y/Y{ano}.json  agregado por RP, órgão, função, ação, GND, modalidade e UF
  raw/y/A{ano}.json  detalhamento por ação, UO, programa e localizador (relatórios)
Os dois levam "pl": true. Orçamentos fiscal e da seguridade social (o de investimento das estatais fica de fora,
como na base do SIOP). Quando a LOA do exercício sair no SIOP, a coleta do SIOP substitui estes arquivos.

Uso: python coleta_ploa.py [--sondar]
Requer mdbtools (mdb-tables, mdb-export).
"""
import csv, io, os, subprocess, sys, tempfile, collections
from comum import baixar, gravar, ler
from coleta_siop import uf, SIGLAS

URL = {2027: 'https://www.congressonacional.leg.br/documents/150599582/159576836/PLOA_2027.mdb/097ef6ca-cda2-41a8-98e9-51d1a992da97'}
ESFERAS = {'1', '2'}  # 1 fiscal, 2 seguridade social (3 = investimento das estatais)


def tabela(f, nome):
    txt = subprocess.run(['mdb-export', f, nome], capture_output=True, text=True, check=True).stdout
    rd = csv.DictReader(io.StringIO(txt))
    return [{k: (v or '').strip() for k, v in r.items()} for r in rd]


def baixar_mdb(ano):
    b, h = baixar(URL[ano], timeout=600)
    f = os.path.join(tempfile.gettempdir(), f'PLOA_{ano}.mdb')
    open(f, 'wb').write(b)
    lm = h.get('Last-Modified') or h.get('last-modified') or ''
    print(f'PLOA {ano}: {len(b)} bytes, base de {lm}')
    return f, lm


def sondar(ano=2027):
    f, _ = baixar_mdb(ano)
    for t in [x for x in subprocess.run(['mdb-tables', '-1', f], capture_output=True, text=True).stdout.splitlines() if x.strip()]:
        rows = tabela(f, t)
        print(f'\n=== {t}: {len(rows)} linhas')
        for r in rows[:3]:
            print('  ', r)


def coletar(ano):
    atual = ler(f'y/Y{ano}.json')
    if atual and not atual.get('pl'):
        print(f'PLOA {ano}: a LOA {ano} já está na base do SIOP; nada a fazer')
        return
    f, lm = baixar_mdb(ano)
    if atual and atual.get('lm') == lm and ler(f'y/A{ano}.json'):
        print(f'PLOA {ano}: banco sem mudança desde {lm}')
        return
    nome = lambda t, k, d: {r[k]: r[d] for r in tabela(f, t)}
    orgao = nome('OR2007_ORGAO', 'COD_ORGAO', 'NOM_ORGAO')
    uos = {r['COD_UO']: r for r in tabela(f, 'OR2007_UNIDADE_ORCAMENTARIA')}
    funcao = nome('OR2007_FUNCAO', 'COD_FUNCAO', 'NOM_FUNCAO')
    acao = nome('OR2007_ACAO', 'COD_ACAO', 'DES_ACAO')
    prog = nome('OR2007_PROGRAMA', 'COD_PROGRAMA', 'DES_PROGRAMA')
    gnd = nome('OR2007_GND', 'COD_GND', 'DES_GND')
    ma = nome('OR2007_MODALIDADE_APLICACAO', 'COD_MA', 'DES_MA')
    rpd = nome('OR2007_Ind_RP', 'COD_RP', 'DES_RP')
    sub = {(r['COD_ACAO'], r['COD_SUBTITULO']): r['NOM_SUBTITULO_COMPLEMENTO'] for r in tabela(f, 'OR2007_SUBTITULO')}
    desp = {r['COD_DESPESA']: r for r in tabela(f, 'OR2007_DESPESA')}

    g, det = collections.defaultdict(float), collections.defaultdict(float)
    tot, fora, n = collections.Counter(), 0.0, 0
    for p in tabela(f, 'OR2007_PROGRAMACAO_DESPESA'):
        d = desp.get(p['COD_DESPESA'])
        v = float(p['VAL_PROG_DESP'] or 0)
        if d is None:
            fora += v
            continue
        tot[d['COD_ESFERA']] += v
        if d['COD_ESFERA'] not in ESFERAS:
            continue
        n += 1
        cuo = d['COD_UO']
        corg = uos.get(cuo, {}).get('COD_ORGAO') or (cuo[:2] + '000')
        sd = sub.get((d['COD_ACAO'], d['COD_SUBTITULO']), '')
        u = uf(sd)
        if u == 'OU':  # localizador sem UF no texto: usa a UF e a região informadas na própria programação
            cu, cr = d.get('UF', ''), d.get('REGIAO', '')
            u = cu if cu in SIGLAS else 'NA' if cu == 'NA' or cr == 'NA' else 'RG' if cr else 'OU'
        g[(p['COD_RP'], corg, d['COD_FUNCAO'], d['COD_ACAO'], p['COD_GND'], p['COD_MA'], u)] += v
        det[(d['COD_ACAO'], cuo, d['COD_PROGRAMA'], d['COD_SUBTITULO'] + '|' + sd, p['COD_RP'], p['COD_GND'], p['COD_MA'], u)] += v

    descs = [rpd, orgao, funcao, acao, gnd, ma]
    dic = [dict() for _ in range(7)]
    rows = []
    for k, v in g.items():
        if abs(v) < .5:
            continue
        idx = []
        for j, c in enumerate(k):
            if c not in dic[j]:
                dic[j][c] = len(dic[j])
            idx.append(dic[j][c])
        rows.append(idx + [round(v), round(v), round(v), 0, 0, 0])
    dims = ['resultado_primario', 'orgao', 'funcao', 'acao', 'grupo_natureza_despesa', 'modalidade_aplicacao', 'uf']
    out_dic = [[[c, descs[j].get(c, '')] for c in dic[j]] for j in range(6)] + [[[c, ''] for c in dic[6]]]
    gravar(f'y/Y{ano}.json', {'ano': ano, 'lm': lm, 'pl': True, 'fonte': 'Banco de dados do PLOA, Congresso Nacional',
                              'dims': dims, 'dic': out_dic, 'rows': rows})

    ddesc = [acao, {c: r['NOM_UO'] for c, r in uos.items()}, prog, None, {}]
    ddic = [dict() for _ in range(5)]
    drows = []
    for k, v in det.items():
        if abs(v) < .5:
            continue
        idx = []
        for j, c in enumerate(k[:4] + ('',)):
            if c not in ddic[j]:
                ddic[j][c] = len(ddic[j])
            idx.append(ddic[j][c])
        drows.append(idx + list(k[4:]) + [round(v), round(v), 0, 0, 0])
    adic = []
    for j, m in enumerate(ddic):
        if j == 3:
            adic.append([[c.split('|')[0], c.split('|', 1)[1]] for c in m])
        else:
            adic.append([[c, (ddesc[j] or {}).get(c, '')] for c in m])
    gravar(f'y/A{ano}.json', {'ano': ano, 'lm': lm, 'pl': True,
                              'cols': ['acao', 'unidade_orcamentaria', 'programa', 'subtitulo', 'plano_orcamentario',
                                       'rp', 'gnd', 'mod', 'uf', 'ini', 'atu', 'emp', 'liq', 'pago'],
                              'dic': adic, 'rows': drows})
    fs = tot['1'] + tot['2']
    print(f'PLOA {ano}: {n} programações; fiscal R$ {tot["1"] / 1e9:,.1f} bi, seguridade R$ {tot["2"] / 1e9:,.1f} bi, '
          f'total F+S R$ {fs / 1e12:.4f} tri; investimento das estatais R$ {tot["3"] / 1e9:,.1f} bi (fora); '
          f'sem despesa associada R$ {fora:,.0f}; {len(rows)} linhas agregadas, {len(drows)} no detalhamento, '
          f'{len(dic[3])} ações, {len(ddic[2])} programas')


def main():
    if '--sondar' in sys.argv:
        sondar()
        return
    falhas = 0
    for ano in URL:
        try:
            coletar(ano)
        except Exception as e:
            falhas += 1
            print(f'PLOA {ano}: falhou ({e}); mantidos os arquivos anteriores', file=sys.stderr)
    if falhas == len(URL):
        sys.exit(1)


if __name__ == '__main__':
    main()
