"""Atualiza data.csv e diario.csv a partir da API SMCE SAS.

Roda no GitHub Actions (ver .github/workflows/atualiza.yml). Só lê a API.
Grava apenas contagens por turma e por dia, sem nomes de alunos.
"""
import csv
import datetime as dt
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from zoneinfo import ZoneInfo

BASE = 'https://www.bolsae.com.br/api-sas/smce.php'
INICIO = dt.date(2026, 8, 29)
TZ = ZoneInfo('America/Sao_Paulo')

NIVEL = {'0': 'Educação Infantil', '1': 'Ensino Fundamental', '2': 'Ensino Médio'}
INFANTIL = {'1': 'Maternal I', '2': 'Maternal II', '3': 'Pré I', '4': 'Pré II'}


class Tabela(HTMLParser):
    """Coleta as linhas da tabela de alunos (células th/td de cada tr)."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.linhas, self._linha, self._cel = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self._linha = []
        elif tag in ('td', 'th') and self._linha is not None:
            self._cel = []

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self._cel is not None:
            self._linha.append(''.join(self._cel).strip())
            self._cel = None
        elif tag == 'tr' and self._linha is not None:
            if len(self._linha) >= 6 and self._linha[0] != 'Unidade':
                self.linhas.append(self._linha)
            self._linha = None

    def handle_data(self, data):
        if self._cel is not None:
            self._cel.append(data)


def consulta(d1, d2, tentativas=3):
    url = f'{BASE}?opt=Dat&consultaD1={d1:%Y-%m-%d}&consultaD2={d2:%Y-%m-%d}'
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 (painel alunos-atendidos)'})
            with urllib.request.urlopen(req, timeout=60) as r:
                html = r.read().decode('utf-8', 'replace')
            p = Tabela()
            p.feed(html)
            return p.linhas
        except Exception as e:  # noqa: BLE001
            if n == tentativas - 1:
                raise
            print(f'erro em {url}: {e}; tentando de novo', file=sys.stderr)
            time.sleep(5)


def eh_novo(matricula_nome):
    """Aluno novo: 3º e 4º dígitos da matrícula são 2 e 7 (ex.: 102700250)."""
    mat = matricula_nome.split('-')[0].strip()
    return mat[2:4] == '27'


def nome_unidade(u):
    return u.split('-')[0].strip()


def nome_serie(g, s):
    if not g or not s:
        return 'Série não informada'
    if s == '0':
        return 'Série não informada'
    if g == '0':
        return INFANTIL.get(s, 'Infantil ' + s)
    if g == '1':
        return s + 'º ano'
    return s + 'ª série EM'


def main():
    agora = dt.datetime.now(TZ)
    hoje = agora.date()
    todos = consulta(INICIO, hoje)
    do_dia = consulta(hoje, hoje)
    if not todos:
        sys.exit('API não retornou alunos; nada foi alterado.')

    # data.csv: alunos por turma (período completo e só hoje)
    agg = {}
    for linhas, col in ((todos, 0), (do_dia, 1)):
        for r in linhas:
            k = (r[0], r[2], r[3], r[4], r[5])
            v = agg.setdefault(k, [0, 0, 0, 0])
            v[col] += 1
            if eh_novo(r[1]):
                v[col + 2] += 1
    stamp = agora.strftime('%d/%m/%Y %H:%M')
    rows = []
    for (u, g, s, t, tu), (n, h, nv, nvh) in agg.items():
        i = u.find('-')
        rows.append([u[:i].strip(), u[i + 1:].strip(), NIVEL.get(g, 'Outro'), int(g or 0) * 10 + int(s or 0),
                     nome_serie(g, s), t, tu or 'Não informado', n, h, stamp, nv, nvh])
    rows.sort(key=lambda x: (x[0], x[3], x[5]))
    with open('data.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['unidade', 'parceiro', 'nivel', 'ordem_serie', 'serie', 'turma', 'turno', 'alunos', 'alunos_hoje', 'atualizado_em', 'novos', 'novos_hoje'])
        w.writerows(rows)

    # permanencia.csv: alunos por tempo de permanência (3º e 4º dígitos da matrícula: 27 = 0 anos, 26 = 1 ano...)
    perm = {}
    for linhas, col in ((todos, 0), (do_dia, 1)):
        for r in linhas:
            cod = r[1].split('-')[0].strip()[2:4]
            if not (len(cod) == 2 and cod.isdigit()):
                continue
            perm.setdefault(cod, [0, 0])[col] += 1
    with open('permanencia.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['codigo', 'anos', 'alunos', 'alunos_hoje'])
        for cod in sorted(perm, reverse=True):
            w.writerow([cod, max(0, 27 - int(cod)), *perm[cod]])

    # inconsistencias.csv: alunos sem turma ou com turma diferente de 5 dígitos (matrícula e só o primeiro nome)
    inc = []
    for r in todos:
        t = r[4]
        if not (t.isdigit() and len(t) == 5):
            nome = r[1].split('-', 1)[1].strip() if '-' in r[1] else ''
            primeiro = nome.split()[0].capitalize() if nome else '—'
            inc.append([nome_unidade(r[0]), r[1].split('-')[0].strip(), primeiro, r[2] or '—', r[3] or '—', t or '—',
                        r[5] or 'Não informado', 'Sem turma' if not t.isdigit() else f'Turma com {len(t)} dígitos'])
    inc.sort()
    with open('inconsistencias.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['unidade', 'matricula', 'primeiro_nome', 'grau', 'serie', 'turma', 'turno', 'problema'])
        w.writerows(inc)

    # diario.csv: alunos por dia e unidade, do início até hoje
    dias = [INICIO + dt.timedelta(days=i) for i in range((hoje - INICIO).days + 1)]
    with ThreadPoolExecutor(max_workers=3) as ex:
        por_dia = list(ex.map(lambda d: consulta(d, d), dias))
    por_dia[-1] = do_dia
    if sum(len(x) for x in por_dia) != len(todos):
        # a API às vezes devolve páginas incompletas sob carga: refaz um dia por vez
        print('soma diária diferente do total; refazendo dia a dia', file=sys.stderr)
        por_dia = [consulta(d, d) for d in dias[:-1]] + [do_dia]
    if sum(len(x) for x in por_dia) != len(todos):
        print(f'aviso: soma diária {sum(len(x) for x in por_dia)} != total {len(todos)}', file=sys.stderr)
    diario = []
    for d, linhas in zip(dias, por_dia):
        cont = {}
        for r in linhas:
            u = nome_unidade(r[0])
            cont[u] = cont.get(u, 0) + 1
        for u in sorted(cont):
            diario.append([d.isoformat(), u, cont[u]])
    with open('diario.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['data', 'unidade', 'alunos'])
        w.writerows(diario)

    # mesmo período do ano anterior, com um dia a mais no fim
    a1 = INICIO.replace(year=INICIO.year - 1)
    try:
        a2 = hoje.replace(year=hoje.year - 1) + dt.timedelta(days=1)
    except ValueError:
        a2 = hoje.replace(year=hoje.year - 1, day=28) + dt.timedelta(days=1)
    ant = {}
    cod_ant = f'{(a1.year + 1) % 100:02d}'
    ant_n = {}
    for r in consulta(a1, a2):
        u = nome_unidade(r[0])
        ant[u] = ant.get(u, 0) + 1
        if r[1][2:4] == cod_ant:
            ant_n[u] = ant_n.get(u, 0) + 1
    with open('anoanterior.csv', 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['unidade', 'alunos', 'novos', 'de', 'ate'])
        for u in sorted(ant):
            w.writerow([u, ant[u], ant_n.get(u, 0), a1.isoformat(), a2.isoformat()])

    print(f'{stamp}: {len(todos)} alunos no período, {len(do_dia)} hoje, '
          f'{sum(r[2] for r in diario)} na soma diária')


if __name__ == '__main__':
    main()
