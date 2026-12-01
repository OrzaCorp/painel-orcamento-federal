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
PAG = 1000  # a API do Transferegov devolve no máximo 1000 registros por consulta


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


def pick(hn, *pads):
    for pad in pads:
        for i, h in enumerate(hn):
            if re.search(pad, h):
                return i
    return None


def convenios():
    """Convênios e parcerias (MROSC) por emenda, do pacote de emendas do Portal da Transparência.
    Cada instrumento vira [tipo, número, convenente, objeto, valor, data de publicação]."""
    b, _ = baixar(PORTAL_ZIP, timeout=600)
    z = zipfile.ZipFile(io.BytesIO(b))
    print('Portal, arquivos no pacote de emendas:', z.namelist())
    conv, n = {}, 0
    for nome in z.namelist():
        nn = norm(nome)
        if 'planodetrabalho' in nn or not ('convenio' in nn or 'parceria' in nn):
            continue
        tipo = 'Convênio' if 'convenio' in nn else 'Parceria (MROSC)'
        rd = csv.reader(io.StringIO(z.read(nome).decode('latin-1')), delimiter=';')
        H = next(rd)
        print(f'Portal, colunas de {nome}:', H)
        hn = [norm(h) for h in H]
        ic = pick(hn, r'codigo.*emenda', r'^emenda parlamentar$')
        cols = [pick(hn, r'numero.*(convenio|parceria|instrumento)', r'codigo da parceria', r'^numero'),
                pick(hn, r'convenente', r'beneficiari', r'(organizacao|entidade|favorecid)'),
                pick(hn, r'objeto'), pick(hn, r'valor'), pick(hn, r'data', r'inicio'), pick(hn, r'situacao')]
        for r in rd:
            if ic is None or len(r) <= ic or not r[ic].strip():
                continue
            n += 1
            item = [tipo] + [(r[i].strip() if i is not None and i < len(r) else '') for i in cols]
            item[3] = item[3][:200]
            conv.setdefault(r[ic].strip(), []).append(item)
    if not conv:
        raise RuntimeError('pacote sem convênios nem parcerias')
    print(f'Portal: {n} convênios e parcerias ligados a {len(conv)} emendas')
    return conv, ['Tipo', 'Número', 'Convenente', 'Objeto', 'Valor', 'Data', 'Situação']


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
