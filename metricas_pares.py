"""Próxima etapa: métricas de revisão dos PRs pareados.

Lê amostra_dois_grupos.csv, baixa cada PR pela API GraphQL do GitHub (os mesmos
campos para os dois grupos), guarda o JSON bruto em dados.sqlite e calcula as
métricas da Seção 3.6. O grupo de cada PR vem da amostra (AIDev ou comparação);
a classificação das nossas heurísticas fica ao lado, para validação.

Uso (precisa do token):
    python metricas_pares.py
    python metricas_pares.py --entrada outra_amostra.csv
Gera metricas_pares.csv e mostra um resumo por grupo.
"""
import argparse
import json
import os
import sys
import time

import pandas as pd
import requests

from coleta import CAMPOS_PR, URL, abrir_banco
from metricas import calcular

CONSULTA = """
query($dono: String!, $nome: String!, $numero: Int!) {
  rateLimit { remaining resetAt }
  repository(owner: $dono, name: $nome) { pullRequest(number: $numero) { %s } }
}
""" % CAMPOS_PR

PRINCIPAIS = ["comentarios_revisao", "commits_apos_1a_revisao", "horas_revisao_ativa"]
SECUNDARIAS = ["horas_ate_1a_revisao", "revisores_distintos", "linhas_alteradas"]


def baixar_pr(token, repo, numero):
    dono, nome = repo.split("/")
    for tentativa in range(5):
        r = requests.post(URL, timeout=60, headers={"Authorization": f"Bearer {token}"},
                          json={"query": CONSULTA,
                                "variables": {"dono": dono, "nome": nome, "numero": int(numero)}})
        if r.status_code in (403, 429, 502, 503):
            espera = int(r.headers.get("Retry-After", 30 * (tentativa + 1)))
            print(f"  HTTP {r.status_code}; aguardando {espera} s")
            time.sleep(espera)
            continue
        r.raise_for_status()
        dados = r.json()
        if dados.get("errors"):
            raise RuntimeError(dados["errors"][0].get("message"))
        return dados["data"]["repository"]["pullRequest"]
    raise RuntimeError("falhou após várias tentativas")


def obter(con, token, repo, numero):
    """Usa o JSON salvo, se já existir; senão baixa e salva."""
    linha = con.execute("SELECT json FROM prs WHERE repo=? AND numero=?", (repo, numero)).fetchone()
    if linha:
        return json.loads(linha[0])
    pr = baixar_pr(token, repo, numero)
    con.execute("INSERT OR REPLACE INTO prs VALUES (?, ?, ?, ?)",
                (repo, numero, pr["createdAt"], json.dumps(pr)))
    con.commit()
    return pr


def resumo(df):
    print("\n=== Resumo por grupo (amostra pequena: apenas descritivo) ===\n")
    print("PRs por grupo e desfecho:")
    print(pd.crosstab(df.grupo, df.desfecho, margins=True, margins_name="total").to_string())
    print("\nMedianas:")
    print(df.groupby("grupo")[PRINCIPAIS + SECUNDARIAS].median().T.to_string())
    print("\nPRs sem revisão de alguém além do autor:")
    print(df.groupby("grupo").sem_revisao_externa.sum().to_string())
    discord = df[df.grupo_heuristica_ok == False]  # noqa: E712
    print(f"\nHeurística x grupo da amostra: {len(df) - len(discord)}/{len(df)} concordam")
    for _, r in discord.iterrows():
        print(f"  {r.repo}#{r.numero}: amostra={r.grupo}, heurística={r.grupo_heuristica} {r.evidencia}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--entrada", default="amostra_dois_grupos.csv")
    p.add_argument("--saida", default="metricas_pares.csv")
    args = p.parse_args()
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        sys.exit("Defina a variável de ambiente GITHUB_TOKEN.")

    amostra = pd.read_csv(args.entrada)
    con = abrir_banco()
    linhas = []
    for i, a in amostra.iterrows():
        numero = int(str(a.url).rstrip("/").split("/")[-1])
        print(f"[{i + 1}/{len(amostra)}] {a.repositorio}#{numero}")
        try:
            pr = obter(con, token, a.repositorio, numero)
        except Exception as e:
            print(f"  erro: {e}; pulando")
            continue
        m = calcular(a.repositorio, pr)
        m["grupo_heuristica"] = m["grupo"]
        m["grupo"] = a.grupo
        m["grupo_heuristica_ok"] = (m["grupo_heuristica"] == "ia_agente") == (a.grupo == "ia_identificada")
        m["agente"] = a.agente if isinstance(a.agente, str) else ""
        m["par"] = a.par
        linhas.append(m)
    con.close()

    df = pd.DataFrame(linhas)
    df.to_csv(args.saida, index=False)
    print(f"\n{len(df)} PRs -> {args.saida}")
    resumo(df)


if __name__ == "__main__":
    main()