"""Etapas 2 e 3 do plano: explorar o AIDev-pop e tirar uma amostra de PRs com IA.

Baixa só as tabelas pequenas do AIDev-pop (dezenas de MB, não os 6,7 GB da base
completa), guarda em aidev_cache/ e gera:
    repositorios_candidatos.csv   repositórios Python/TS com mais PRs de agentes
    amostra_ia.csv                N PRs por agente, já no formato da etapa 5

Uso:
    python aidev_amostra.py                 (5 PRs por agente)
    python aidev_amostra.py --n 3 --repos dono/repo1 dono/repo2
"""
import argparse
import os

import pandas as pd
import requests

BASE = "https://huggingface.co/datasets/hao-li/AIDev/resolve/v5/"
CACHE = "aidev_cache/v5"
SEMENTE = 42


def tabela(nome):
    """Baixa a tabela uma única vez e lê do disco nas próximas execuções."""
    os.makedirs(CACHE, exist_ok=True)
    caminho = os.path.join(CACHE, f"{nome}.parquet")
    if not os.path.exists(caminho):
        print(f"Baixando {nome}.parquet...")
        with requests.get(BASE + f"{nome}.parquet", stream=True, timeout=120) as r:
            r.raise_for_status()
            with open(caminho, "wb") as f:
                for parte in r.iter_content(1 << 20):
                    f.write(parte)
    return pd.read_parquet(caminho)


def nome_repo(repo_url):
    # https://api.github.com/repos/dono/nome -> dono/nome
    return "/".join(str(repo_url).rstrip("/").split("/")[-2:])


def carregar_prs():
    prs = tabela("pull_request")
    prs["repositorio"] = prs["repo_url"].map(nome_repo)
    prs["created_at"] = pd.to_datetime(prs["created_at"], utc=True)
    return prs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=5, help="PRs por agente na amostra")
    p.add_argument("--repos", nargs="*", help="limitar a amostra a estes repositórios")
    args = p.parse_args()

    prs = carregar_prs()
    print(f"\nAIDev-pop: {len(prs)} PRs em {prs.repositorio.nunique()} repositórios")
    print(f"Período: {prs.created_at.min():%d/%m/%Y} a {prs.created_at.max():%d/%m/%Y}")
    print("\nPRs por agente:")
    print(prs.agent.value_counts().to_string())

    # Revisões por PR (para saber quais PRs têm dados de revisão)
    revisoes = tabela("pr_reviews").groupby("pr_id").size().rename("revisoes")
    prs = prs.join(revisoes, on="id")
    prs["revisoes"] = prs["revisoes"].fillna(0).astype(int)

    # Repositórios candidatos: Python ou TypeScript, ordenados por nº de PRs de agentes
    try:
        repos = tabela("repository")[["full_name", "language", "stars"]]
        cand = (prs.groupby("repositorio")
                   .agg(prs_agentes=("id", "size"), agentes=("agent", "nunique"),
                        primeiro=("created_at", "min"), ultimo=("created_at", "max"))
                   .reset_index()
                   .merge(repos, left_on="repositorio", right_on="full_name", how="left")
                   .drop(columns="full_name"))
        cand = cand[cand.language.isin(["Python", "TypeScript"])]
        cand = cand.sort_values("prs_agentes", ascending=False)
        cand.to_csv("repositorios_candidatos.csv", index=False)
        print(f"\n{len(cand)} repositórios Python/TS -> repositorios_candidatos.csv")
        print(cand.head(10).to_string(index=False))
    except Exception as e:  # a tabela de repositórios é só apoio
        print(f"\n(aviso: não foi possível ler a tabela de repositórios: {e})")

    # Amostra de PRs com IA, no formato pedido na etapa 5
    base = prs[prs.repositorio.isin(args.repos)] if args.repos else prs
    amostra = base.sample(frac=1, random_state=SEMENTE).groupby("agent").head(args.n)
    saida = pd.DataFrame({
        "pr_id": amostra["id"],
        "url": amostra["html_url"],
        "repositorio": amostra["repositorio"],
        "data_criacao": amostra["created_at"].dt.strftime("%Y-%m-%d"),
        "grupo": "ia_identificada",
        "agente": amostra["agent"],
        "fonte": "AIDev-pop (hao-li/AIDev, tabela pull_request)",
        "criterio_classificacao": "rótulo do AIDev: agente=" + amostra["agent"],
        "revisoes": amostra["revisoes"],
    })
    saida.to_csv("amostra_ia.csv", index=False)
    print(f"\n{len(saida)} PRs com IA -> amostra_ia.csv")
    print(saida[["agente", "repositorio", "data_criacao", "url"]].to_string(index=False))


if __name__ == "__main__":
    main()
