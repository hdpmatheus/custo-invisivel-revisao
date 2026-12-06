"""Etapa 4 (coleta): baixa os PRs de um repositório, mês a mês, e guarda o JSON
bruto no SQLite. Meses já coletados são pulados, então dá para interromper e
retomar a qualquer momento.

Uso:
    export GITHUB_TOKEN=ghp_...          (Windows: set GITHUB_TOKEN=ghp_...)
    python coleta.py pallets/flask --inicio 2023-01 --fim 2026-08
"""
import argparse
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

import requests

from config import DB_PATH

URL = "https://api.github.com/graphql"

CAMPOS_PR = """
number title body url state isDraft createdAt closedAt mergedAt
additions deletions changedFiles headRefName authorAssociation
author { login __typename }
mergedBy { login }
assignees(first: 5) { nodes { login } }
labels(first: 20) { nodes { name } }
commits(first: 100) { totalCount nodes { commit { committedDate message } } }
reviews(first: 100) { totalCount nodes {
    author { login __typename } state submittedAt body
    comments(first: 100) { totalCount nodes { createdAt } } } }
comments(first: 100) { totalCount nodes { author { login __typename } createdAt } }
timelineItems(first: 20, itemTypes: [READY_FOR_REVIEW_EVENT]) {
    nodes { ... on ReadyForReviewEvent { createdAt } } }
"""

CONSULTA = """
query($q: String!, $cursor: String) {
  rateLimit { remaining resetAt }
  search(query: $q, type: ISSUE, first: 20, after: $cursor) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ... on PullRequest { %s } }
  }
}
""" % CAMPOS_PR


def abrir_banco():
    con = sqlite3.connect(DB_PATH)
    con.execute("""CREATE TABLE IF NOT EXISTS prs (
        repo TEXT, numero INTEGER, criado TEXT, json TEXT,
        PRIMARY KEY (repo, numero))""")
    con.execute("""CREATE TABLE IF NOT EXISTS meses_coletados (
        repo TEXT, mes TEXT, total INTEGER, PRIMARY KEY (repo, mes))""")
    return con


def meses(inicio, fim):
    a, m = map(int, inicio.split("-"))
    a_fim, m_fim = map(int, fim.split("-"))
    while (a, m) <= (a_fim, m_fim):
        yield a, m
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)


def executar(token, q, cursor):
    """Uma requisição, com espera no limite de taxa e novas tentativas em falhas."""
    for tentativa in range(6):
        try:
            r = requests.post(URL, json={"query": CONSULTA, "variables": {"q": q, "cursor": cursor}},
                              headers={"Authorization": f"Bearer {token}"}, timeout=60)
        except requests.RequestException as e:
            print(f"  erro de rede ({e}); nova tentativa em 30 s")
            time.sleep(30)
            continue
        if r.status_code in (403, 429, 502, 503):  # limite secundário ou instabilidade
            espera = int(r.headers.get("Retry-After", 60 * (tentativa + 1)))
            print(f"  HTTP {r.status_code}; aguardando {espera} s")
            time.sleep(espera)
            continue
        r.raise_for_status()
        dados = r.json()
        if "errors" in dados and not dados.get("data"):
            raise RuntimeError(dados["errors"])
        limite = dados["data"]["rateLimit"]
        if limite["remaining"] < 50:
            reset = datetime.fromisoformat(limite["resetAt"].replace("Z", "+00:00"))
            espera = max(0, (reset - datetime.now(timezone.utc)).total_seconds()) + 5
            print(f"  limite da API quase no fim; aguardando {espera / 60:.0f} min")
            time.sleep(espera)
        return dados["data"]["search"]
    raise RuntimeError("Falhou após várias tentativas")


def coletar_mes(con, token, repo, ano, mes):
    fim = f"{ano + 1}-01-01" if mes == 12 else f"{ano}-{mes + 1:02d}-01"
    q = f"repo:{repo} is:pr created:{ano}-{mes:02d}-01..{fim}"
    cursor, total = None, 0
    while True:
        pagina = executar(token, q, cursor)
        if cursor is None and pagina["issueCount"] > 1000:
            print(f"  AVISO: {pagina['issueCount']} PRs no mês; a busca só devolve 1000")
        for pr in pagina["nodes"]:
            if not pr or pr["createdAt"] >= fim:  # o limite superior da busca é inclusivo
                continue
            con.execute("INSERT OR REPLACE INTO prs VALUES (?, ?, ?, ?)",
                        (repo, pr["number"], pr["createdAt"], json.dumps(pr)))
            total += 1
        if not pagina["pageInfo"]["hasNextPage"]:
            break
        cursor = pagina["pageInfo"]["endCursor"]
    return total


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repo", help="dono/nome, ex.: pallets/flask")
    p.add_argument("--inicio", default="2023-01", help="AAAA-MM")
    p.add_argument("--fim", default="2026-08", help="AAAA-MM")
    args = p.parse_args()

    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Defina a variável de ambiente GITHUB_TOKEN.")

    con = abrir_banco()
    agora = datetime.now()
    for ano, mes in meses(args.inicio, args.fim):
        chave = f"{ano}-{mes:02d}"
        if con.execute("SELECT 1 FROM meses_coletados WHERE repo=? AND mes=?",
                       (args.repo, chave)).fetchone():
            continue
        print(f"{args.repo} {chave}...")
        total = coletar_mes(con, token, args.repo, ano, mes)
        # só marca como concluído o mês que já terminou
        if (ano, mes) < (agora.year, agora.month):
            con.execute("INSERT OR REPLACE INTO meses_coletados VALUES (?, ?, ?)",
                        (args.repo, chave, total))
        con.commit()
        print(f"  {total} PRs")
    con.close()


if __name__ == "__main__":
    main()
