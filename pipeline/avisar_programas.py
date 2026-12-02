"""Avisa quando há programas novos abertos no Transferegov (texto em novos_programas.md).

1. Abre uma issue no repositório: o GitHub envia e-mail ao dono da conta e mostra no aplicativo do GitHub.
2. Se os segredos SMTP_SERVIDOR, SMTP_USUARIO, SMTP_SENHA e AVISO_PARA estiverem configurados no repositório,
   envia também um e-mail direto (ex.: para adm@orza.com.br).
"""
import datetime, json, os, re, smtplib, ssl, urllib.request
from email.message import EmailMessage

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
ARQ = os.path.join(RAIZ, 'novos_programas.md')


def main():
    if os.environ.get('AVISO_TESTE') == 'sim':  # disparo manual só para conferir se o e-mail chega
        open(ARQ, 'w', encoding='utf-8').write(
            '0 programa(s): mensagem de teste do aviso de programas abertos no Transferegov.\n\n'
            'Se você recebeu este e-mail, o aviso está funcionando. '
            'Lista completa: https://orzacorp.github.io/painel-orcamento-federal/programas.html\n')
    if not os.path.exists(ARQ):
        print('Sem programas novos: nenhum aviso enviado.')
        return
    corpo = open(ARQ, encoding='utf-8').read()
    n = re.match(r'(\d+)', corpo)
    hoje = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=-3))).strftime('%d/%m/%Y')
    titulo = f"{n.group(1) if n else 'Novos'} programa(s) aberto(s) no Transferegov em {hoje}"
    if os.environ.get('AVISO_TESTE') == 'sim':
        titulo = f'Teste do aviso de programas abertos no Transferegov ({hoje})'

    token, repo = os.environ.get('GITHUB_TOKEN'), os.environ.get('GITHUB_REPOSITORY')
    if token and repo:
        req = urllib.request.Request(
            f'https://api.github.com/repos/{repo}/issues', method='POST',
            data=json.dumps({'title': titulo, 'body': corpo, 
                             'assignees': [repo.split('/')[0]]}).encode(),
            headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                print('Aviso criado:', json.load(r).get('html_url'))
        except Exception as e:
            print('Não foi possível criar a issue de aviso:', e)

    serv, usu, senha, para = (os.environ.get(k) for k in ('SMTP_SERVIDOR', 'SMTP_USUARIO', 'SMTP_SENHA', 'AVISO_PARA'))
    if serv and usu and senha and para:
        msg = EmailMessage()
        msg['Subject'], msg['From'], msg['To'] = titulo, usu, para
        texto = re.sub(r'\*\*|###\s*', '', corpo).replace('  \n', '\n')
        msg.set_content(texto)
        host, _, porta = serv.partition(':')
        porta = int(porta or 465)
        try:
            if porta == 465:
                with smtplib.SMTP_SSL(host, porta, context=ssl.create_default_context(), timeout=60) as s:
                    s.login(usu, senha); s.send_message(msg)
            else:
                with smtplib.SMTP(host, porta, timeout=60) as s:
                    s.starttls(context=ssl.create_default_context()); s.login(usu, senha); s.send_message(msg)
            print('E-mail enviado para', para)
        except Exception as e:
            print('Falha no envio do e-mail:', e)
    else:
        print('E-mail direto não configurado (segredos SMTP ausentes).')


if __name__ == '__main__':
    main()
