"""Liga cada emenda ao seu instrumento de execução.

1. Transferências especiais: API do Transferegov (planos de ação e empenhos). O plano de ação
   traz o número da emenda no mesmo formato do Portal da Transparência (AAAA + autor + sequencial).
2. Convênios e contratos de repasse: arquivo de convênios por emenda do Portal da Transparência
   (download "emendas-parlamentares/UNICO").

Saída: raw/instrumentos.json
  {te: {cod_emenda: [[plano, ano, situacao, beneficiario, uf, custeio, investimento, [[ne, data, gnd, mod, valor], ...]], ...]},
   conv: {cod_emenda: [[numero, convenente, objeto, valor, ...], ...]}, cols_conv: [...], data: 'dd/mm/aaaa'}
Cada parte falha de forma independente: se uma fonte estiver fora, a parte anterior é mantida.
"""
import csv, io, re, sys, zipfile, datetime, unicodedata
from urllib.parse import urlencode
from comum import baixar, baixar_json, gravar, ler

TE = 'https://api.transferegov.gestao.gov.br/transferenciasespeciais/'
PORTAL_ZIP = 'https://portaldatransparencia.gov.br/download-de-dados/emendas-parlamentares/UNICO'
PAG = 5000


def pagina(recurso, campos, ordem):
    out = []
    for off in range(0, 2_000_000, PAG):
        q = urlencode({'select': campos, 'order': ordem, 'limit': PAG, 'offset': off})
        lote = baixar_json(TE + recurso + '?' + q, timeout=300)
        out += lote
        if len(lote) < PAG:
            break
    return out


def transferencias_especiais():
    planos = pagina('plano_acao_especial',
                    'id_plano_acao,codigo_plano_acao,ano_plano_acao,situacao_plano_acao,nome_beneficiario_plano_acao,'
                    'uf_beneficiario_plano_acao,numero_emenda_parlamentar_plano_acao,valor_custeio_plano_acao,'
                    'valor_investimento_plano_acao', 'id_plano_acao')
    emp = pagina('empenho_especial',
                 'id_plano_acao,numero_empenho,data_emissao_empenho,grupo_natureza_despesa_empenho,'
                 'modalidade_despesa_empenho,valor_empenho,descricao_tipo_documento_empenho', 'id_empenho')
    por_plano = {}
    for e in emp:
        v = float(e.get('valor_empenho') or 0)
        if 'anula' in (e.get('descricao_tipo_documento_empenho') or '').lower():
            v = -abs(v)
        por_plano.setdefault(e['id_plano_acao'], []).append(
            [e.get('numero_empenho'), e.get('data_emissao_empenho'), str(e.get('grupo_natureza_despesa_empenho') or ''),
             str(e.get('modalidade_despesa_empenho') or ''), round(v, 2)])
    te = {}
    for p in planos:
        cod = (p.get('numero_emenda_parlamentar_plano_acao') or '').strip()
        if not cod:
            continue
        te.setdefault(cod, []).append([p.get('codigo_plano_acao'), p.get('ano_plano_acao'), p.get('situacao_plano_acao'),
                                       p.get('nome_beneficiario_plano_acao'), p.get('uf_beneficiario_plano_acao'),
                                       round(float(p.get('valor_custeio_plano_acao') or 0), 2),
                                       round(float(p.get('valor_investimento_plano_acao') or 0), 2),
                                       por_plano.get(p['id_plano_acao'], [])])
    print(f'Transferegov: {len(planos)} planos de ação, {len(emp)} empenhos, {len(te)} emendas com plano')
    return te


def norm(s):
    return unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()


def convenios():
    b, _ = baixar(PORTAL_ZIP, timeout=600)
    z = zipfile.ZipFile(io.BytesIO(b))
    print('Portal, arquivos no pacote de emendas:', z.namelist())
    nome = next((n for n in z.namelist() if 'conv' in norm(n)), None)
    if not nome:
        raise RuntimeError('pacote sem arquivo de convênios')
    texto = z.read(nome).decode('latin-1')
    rd = csv.reader(io.StringIO(texto), delimiter=';')
    H = next(rd)
    print('Portal, colunas de convênios:', H)
    hn = [norm(h) for h in H]
    ic = next(i for i, h in enumerate(hn) if 'codigo' in h and 'emenda' in h)
    keep = [i for i, h in enumerate(hn) if i != ic and not re.search(r'nome do autor|codigo do autor|numero da emenda|ano da emenda|tipo de emenda', h)]
    conv = {}
    n = 0
    for r in rd:
        if len(r) <= ic or not r[ic].strip():
            continue
        n += 1
        conv.setdefault(r[ic].strip(), []).append([r[i].strip() for i in keep])
    print(f'Portal: {n} convênios ligados a {len(conv)} emendas')
    return conv, [H[i] for i in keep]


def main():
    ant = ler('instrumentos.json', {'te': {}, 'conv': {}, 'cols_conv': []})
    ok = 0
    try:
        ant['te'] = transferencias_especiais()
        ok += 1
    except Exception as e:
        print(f'Transferegov: falhou ({e}); mantidos os dados anteriores', file=sys.stderr)
    try:
        ant['conv'], ant['cols_conv'] = convenios()
        ok += 1
    except Exception as e:
        print(f'Portal (convênios): falhou ({e}); mantidos os dados anteriores', file=sys.stderr)
    if ok:
        ant['data'] = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=3)).strftime('%d/%m/%Y')
        gravar('instrumentos.json', ant)
    else:
        sys.exit(1)


if __name__ == '__main__':
    main()
