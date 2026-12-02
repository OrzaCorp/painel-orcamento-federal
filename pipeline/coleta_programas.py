"""Programas do Transferegov (módulo Discricionárias e Legais) abertos para receber propostas.

Fonte: arquivos CSV de dados abertos publicados diariamente (por volta das 8h15 de Brasília) em
https://api-publica.transferegov.gestao.gov.br/downloads
  - siconv_programa.zip              uma linha por programa x UF x natureza jurídica x ação
  - siconv_programa_proponentes.zip  proponentes habilitados em cada programa (emenda e beneficiário específico)
  - siconv_proponentes.zip           cadastro dos proponentes (CNPJ, nome, município, UF)

Regra de "apto a receber propostas" (aberto): situação DISPONIBILIZADO e a data de hoje dentro de pelo menos um dos três prazos
de recebimento de propostas do programa:
  - proposta voluntária (aberto a qualquer proponente que atenda à natureza jurídica/UF do programa)
  - emenda parlamentar (só proponentes indicados por emenda)
  - beneficiário específico (só proponentes indicados pelo concedente)

Também entram, como "não aptos", os demais programas disponibilizados no ano corrente e os que têm
prazo por vencer, com o motivo (prazo encerrado, prazo ainda não começou, cadastrado, inativo).

Saídas em raw/programas/:
  abertos.json     programas abertos hoje e os que abrem nos próximos dias
  proponentes.json proponentes habilitados dos programas listados
  historico.json   primeira data em que cada programa/tipo de acesso apareceu aberto
Fora de raw/: novos_programas.md, texto do aviso quando há programas novos (apagado quando não há).
"""
import csv, datetime, io, json, os, sys, zipfile, collections

sys.path.insert(0, os.path.dirname(__file__))
from comum import baixar, gravar, ler, RAW

BASE = 'https://api-publica.transferegov.gestao.gov.br/downloads/dadosgov/'
PAGINA = 'https://orzacorp.github.io/painel-orcamento-federal/programas.html'
BRT = datetime.timezone(datetime.timedelta(hours=-3))
HOJE = datetime.datetime.now(BRT).date()
JANELAS = (('vol', 'DT_PROG_INI_RECEB_PROP', 'DT_PROG_FIM_RECEB_PROP'),
           ('emenda', 'DT_PROG_INI_EMENDA_PAR', 'DT_PROG_FIM_EMENDA_PAR'),
           ('esp', 'DT_PROG_INI_BENEF_ESP', 'DT_PROG_FIM_BENEF_ESP'))
NOME_TIPO = {'vol': 'Proposta voluntária (aberto a todos)', 'emenda': 'Emenda parlamentar',
             'esp': 'Beneficiário específico'}
DIAS_EM_BREVE = 30
SITUACOES = {'DISPONIBILIZADO': 'Disponibilizado', 'CADASTRADO': 'Cadastrado (ainda não disponibilizado)',
             'INATIVO': 'Inativo'}

csv.field_size_limit(10 ** 8)


def linhas(arquivo):
    """Baixa o .zip e percorre o CSV de dentro dele como dicionários."""
    b, _ = baixar(BASE + arquivo, timeout=600)
    z = zipfile.ZipFile(io.BytesIO(b))
    nome = z.namelist()[0]
    with z.open(nome) as f:
        texto = io.TextIOWrapper(f, encoding='utf-8-sig', errors='replace', newline='')
        yield from csv.DictReader(texto, delimiter=';')


def data(s):
    try:
        d, m, a = (s or '').strip().split('/')
        return datetime.date(int(a), int(m), int(d))
    except ValueError:
        return None


def iso(d):
    return d.isoformat() if d else None


def main():
    carga = None
    try:
        b, _ = baixar(BASE + 'data_carga_siconv.zip')
        z = zipfile.ZipFile(io.BytesIO(b))
        carga = z.read(z.namelist()[0]).decode('utf-8', 'replace').split()[1:3]
        carga = ' '.join(carga)
    except Exception as e:
        print('data da carga indisponível:', e)

    progs = {}
    for r in linhas('siconv_programa.zip'):
        sit = (r.get('SIT_PROGRAMA') or '').strip()
        if sit not in SITUACOES:
            continue
        jan = {}
        for k, a, f in JANELAS:
            ini, fim = data(r.get(a)), data(r.get(f))
            if ini and fim:
                jan[k] = (ini, fim)
        ano = (r.get('ANO_DISPONIBILIZACAO') or '').strip()
        # entram os programas do ano corrente (aptos ou não) e qualquer programa com prazo ainda por vencer
        if ano != str(HOJE.year) and not any(fim >= HOJE for _, fim in jan.values()):
            continue
        pid = r['ID_PROGRAMA'].strip()
        p = progs.get(pid)
        if p is None:
            p = progs[pid] = {
                'id': pid, 'cod': r['COD_PROGRAMA'].strip(), 'nome': ' '.join(r['NOME_PROGRAMA'].split()),
                'codOrgao': r['COD_ORGAO_SUP_PROGRAMA'].strip(), 'orgao': ' '.join(r['DESC_ORGAO_SUP_PROGRAMA'].split()),
                'disp': iso(data(r.get('DATA_DISPONIBILIZACAO'))), 'ano': ano, 'sit': sit,
                'subtipo': (r.get('NOME_SUBTIPO_PROGRAMA') or '').strip(),
                'jan': {}, 'mod': set(), 'nat': set(), 'uf': set(), 'acao': set()}
        if sit == 'DISPONIBILIZADO':
            p['sit'] = sit
        for k, (ini, fim) in jan.items():
            atual = p['jan'].get(k)
            p['jan'][k] = (min(ini, atual[0]), max(fim, atual[1])) if atual else (ini, fim)
        for campo, col in (('mod', 'MODALIDADE_PROGRAMA'), ('nat', 'NATUREZA_JURIDICA_PROGRAMA'),
                           ('uf', 'UF_PROGRAMA'), ('acao', 'ACAO_ORCAMENTARIA')):
            v = (r.get(col) or '').strip()
            if v:
                p[campo].add(v)

    abertos, embreve, outros = [], [], []
    for p in progs.values():
        disp = p['sit'] == 'DISPONIBILIZADO'
        p['aberto'] = [k for k, (ini, fim) in p['jan'].items() if disp and ini <= HOJE <= fim] 
        futuros = [ini for ini, fim in p['jan'].values() if ini > HOJE]
        p['apto'] = bool(p['aberto'])
        if p['apto']:
            p['motivo'] = ''
            abertos.append(p)
            continue
        if not disp:
            p['motivo'] = SITUACOES[p['sit']]
        elif futuros:
            p['motivo'] = 'Prazo ainda não começou'
        elif p['jan']:
            p['motivo'] = 'Prazo de propostas encerrado'
        else:
            p['motivo'] = 'Sem prazo de propostas cadastrado'
        if disp and futuros and min(futuros) <= HOJE + datetime.timedelta(days=DIAS_EM_BREVE):
            embreve.append(p)
        else:
            outros.append(p)
    lista = abertos + embreve + outros
    ids = {p['id'] for p in abertos + embreve}  # proponentes habilitados só para quem está apto ou abre em breve
    print('aptos (abertos hoje):', len(abertos), '| abrem em até', DIAS_EM_BREVE, 'dias:', len(embreve),
          '| demais não aptos:', len(outros))
    if not abertos:
        raise SystemExit('Nenhum programa aberto encontrado: arquivo vazio ou formato alterado. Dados anteriores mantidos.')

    # proponentes habilitados (emenda e beneficiário específico)
    hab = collections.defaultdict(set)
    for r in linhas('siconv_programa_proponentes.zip'):
        pid = (r.get('ID_PROGRAMA') or '').strip()
        if pid in ids:
            hab[pid].add((r.get('ID_PROPONENTE') or '').strip())
    precisa = set().union(*hab.values()) if hab else set()
    cad = {}
    for r in linhas('siconv_proponentes.zip'):
        i = (r.get('ID_PROPONENTE') or '').strip()
        if i in precisa:
            cad[i] = [(r.get('IDENTIF_PROPONENTE') or '').strip(), ' '.join((r.get('NM_PROPONENTE') or '').split()),
                      (r.get('MUNICIPIO_PROPONENTE') or '').strip(), (r.get('UF_PROPONENTE') or '').strip()]
    ent, eidx = [], {}
    rel = {}
    for pid, s in hab.items():
        lst = []
        for i in s:
            if i not in cad:
                continue
            if i not in eidx:
                eidx[i] = len(ent); ent.append(cad[i])
            lst.append(eidx[i])
        rel[pid] = sorted(lst)

    # histórico: quando cada programa/tipo apareceu aberto pela primeira vez
    hist = ler('programas/historico.json', None)
    primeira_carga = hist is None
    hist = hist or {'_inicio': HOJE.isoformat()}
    novos = []
    for p in abertos:
        for k in p['aberto']:
            chave = f"{p['id']}:{k}"
            if chave not in hist:
                hist[chave] = HOJE.isoformat()
                if not primeira_carga:
                    novos.append((p, k))

    def saida(p):
        return {'id': p['id'], 'cod': p['cod'], 'nome': p['nome'], 'codOrgao': p['codOrgao'], 'orgao': p['orgao'],
                'disp': p['disp'], 'ano': p['ano'], 'subtipo': p['subtipo'],
                'apto': p['apto'], 'sit': SITUACOES[p['sit']], 'motivo': p['motivo'],
                'jan': {k: [iso(a), iso(b)] for k, (a, b) in p['jan'].items()}, 'aberto': p['aberto'],
                'visto': {k: hist.get(f"{p['id']}:{k}") for k in p['aberto']},
                'mod': sorted(p['mod']), 'nat': sorted(p['nat']), 'uf': sorted(p['uf']), 'acao': sorted(p['acao']),
                'nHab': len(rel.get(p['id'], []))}

    lista.sort(key=lambda p: (p['orgao'], p['cod']))
    gravar('programas/abertos.json', {
        'inicio': hist.get('_inicio'), 'atualizado': datetime.datetime.now(BRT).strftime('%d/%m/%Y %H:%M'), 'carga': carga, 'hoje': HOJE.isoformat(),
        'tipos': NOME_TIPO, 'programas': [saida(p) for p in lista]})
    gravar('programas/proponentes.json', {'cols': ['cnpj', 'nome', 'municipio', 'uf'], 'ent': ent, 'rel': rel})
    gravar('programas/historico.json', hist)

    md = os.path.join(RAW, '..', 'novos_programas.md')  # fora de raw/: só serve para o aviso desta execução
    if novos:
        por_org = collections.defaultdict(list)
        for p, k in novos:
            por_org[p['orgao']].append((p, k))
        t = [f"{len(novos)} programa(s) passaram a receber propostas no Transferegov "
             f"(dados de {carga or HOJE.strftime('%d/%m/%Y')}).", '', f'Lista completa e filtros: {PAGINA}', '']
        for org in sorted(por_org):
            t.append(f'### {org}')
            for p, k in sorted(por_org[org], key=lambda x: x[0]['cod']):
                ini, fim = p['jan'][k]
                t.append(f"- **{p['cod']}** {p['nome']}  \n  {NOME_TIPO[k]}, de {ini:%d/%m/%Y} a {fim:%d/%m/%Y}"
                         + (f" · {len(rel.get(p['id'], []))} proponente(s) habilitado(s)" if k != 'vol' and rel.get(p['id']) else ''))
            t.append('')
        open(md, 'w', encoding='utf-8').write('\n'.join(t))
        print('novos:', len(novos))
    elif os.path.exists(md):
        os.remove(md)
    if primeira_carga:
        print('primeira carga: programas atuais registrados sem aviso')


if __name__ == '__main__':
    main()
