"""Etapas 4 e 5 do plano: montar o grupo de comparação (PRs sem participação
identificada de IA) nos mesmos repositórios e meses dos PRs do AIDev.

Procedimento, para cada repositório:
  1. sorteia N PRs do AIDev nesse repositório;
  2. para cada um, busca pela API do GitHub outros PRs do mesmo repositório e mês;
  3. descarta os que estão no AIDev e os abertos por bots;
  4. confere branch, descrição e commits de cada candidato em busca de marcas de IA:
     com marca -> 'duvidoso' (registrado, mas fora do grupo de comparação);
     sem marca -> 'sem_ia_identificada';
  5. pareia um PR sem IA identificada com cada PR do AIDev.

Uso (precisa do token: export GITHUB_TOKEN=...):
    python grupo_comparacao.py dono/repo1 dono/repo2 --n 5
Gera amostra_dois_grupos.csv e casos_duvidosos.csv.
"""
import argparse
import os
import time

import pandas as pd
import requests

from aidev_amostra import SEMENTE, carregar_prs
from config import AGENTES_BRANCH, AGENTES_LOGIN, AGENTES_TEXTO, TERMOS_TEXTUAIS

API = "https://api.github.com"
SESSAO = requests.Session()
SESSAO.headers["Accept"] = "application/vnd.github+json"
if os.environ.get("GITHUB_TOKEN"):
    SESSAO.headers["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"


def get(caminho, **params):
    """GET com espera automática quando o limite da API acaba."""
    for tentativa in range(8):
        try:
            r = SESSAO.get(API + caminho, params=params, timeout=60)
        except requests.RequestException as e:
            print(f"  erro de rede ({e}); nova tentativa em 30 s")
            time.sleep(30)
            continue
        if r.status_code in (403, 429):
            if r.headers.get("X-RateLimit-Remaining") == "0":  # limite principal
                espera = max(5, int(r.headers["X-RateLimit-Reset"]) - int(time.time()) + 2)
            else:  # limite secundário (muitas requisições seguidas)
                espera = int(r.headers.get("Retry-After", 60 * (tentativa + 1)))
            print(f"  limite da API; aguardando {espera} s")
            time.sleep(espera)
            continue
        if r.status_code in (500, 502, 503, 504):
            time.sleep(10 * (tentativa + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError(f"falhou após várias tentativas: {caminho}")


def eh_bot(usuario):
    return usuario["type"] == "Bot" or usuario["login"].lower().endswith("[bot]")


def marca_de_ia(repo, numero, pr_busca):
    """Devolve o critério que indica IA, ou None se nada foi encontrado."""
    login = pr_busca["user"]["login"].lower().removesuffix("[bot]")
    if login in AGENTES_LOGIN:
        return f"autor é conta de agente ({login})"
    detalhe = get(f"/repos/{repo}/pulls/{numero}")
    branch = detalhe["head"]["ref"].lower()
    for prefixo in AGENTES_BRANCH:
        if branch.startswith(prefixo):
            return f"branch de agente ({branch})"
    commits = get(f"/repos/{repo}/pulls/{numero}/commits", per_page=100)
    texto = (pr_busca.get("title") or "") + "\n" + (pr_busca.get("body") or "") + "\n" + \
        "\n".join(c["commit"]["message"] for c in commits)
    for padrao, agente in AGENTES_TEXTO:
        if m := padrao.search(texto):
            return f"assinatura de agente ({m.group(0)})"
    if m := TERMOS_TEXTUAIS.search(texto):
        return f"menção textual a IA ('{m.group(0)}')"
    return None


def candidatos_do_mes(repo, mes, excluir):
    """PRs do repositório criados no mês, fora do AIDev e não abertos por bots."""
    ano, m = mes.year, mes.month
    fim = f"{ano + 1}-01-01" if m == 12 else f"{ano}-{m + 1:02d}-01"
    q = f"repo:{repo} is:pr created:{ano}-{m:02d}-01..{fim}"
    itens = get("/search/issues", q=q, per_page=100)["items"]
    return [i for i in itens
            if i["number"] not in excluir and not eh_bot(i["user"]) and i["created_at"] < fim]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("repos", nargs="+", help="dono/nome de cada repositório")
    p.add_argument("--n", type=int, default=5, help="pares por repositório")
    args = p.parse_args()
    if "Authorization" not in SESSAO.headers:
        print("Aviso: sem GITHUB_TOKEN a API permite poucas requisições por hora.\n")

    prs = carregar_prs()
    linhas, duvidosos = [], []
    for repo in args.repos:
        do_repo = prs[prs.repositorio.str.lower() == repo.lower()]
        if do_repo.empty:
            print(f"{repo}: nenhum PR no AIDev-pop; pulando")
            continue
        excluir = set(do_repo["number"])
        usados, pares = set(), 0
        print(f"{repo}: {len(do_repo)} PRs no AIDev")
        for _, ia in do_repo.sample(frac=1, random_state=SEMENTE).iterrows():
            if pares >= args.n:
                break
            mes = ia["created_at"]
            for cand in candidatos_do_mes(repo, mes, excluir | usados):
                usados.add(cand["number"])
                criterio = marca_de_ia(repo, cand["number"], cand)
                if criterio:
                    duvidosos.append({"url": cand["html_url"], "repositorio": repo,
                                      "data_criacao": cand["created_at"][:10],
                                      "criterio": criterio})
                    continue
                par = f"{repo}#{ia['number']}"
                linhas += [
                    {"pr_id": ia["id"], "url": ia["html_url"], "repositorio": repo,
                     "data_criacao": f"{mes:%Y-%m-%d}", "grupo": "ia_identificada",
                     "agente": ia["agent"], "fonte": "AIDev-pop",
                     "criterio_classificacao": f"rótulo do AIDev: agente={ia['agent']}", "par": par},
                    {"pr_id": cand["id"], "url": cand["html_url"], "repositorio": repo,
                     "data_criacao": cand["created_at"][:10], "grupo": "sem_ia_identificada",
                     "agente": "", "fonte": "API do GitHub (busca por repositório e mês)",
                     "criterio_classificacao": "fora do AIDev, autor humano, sem marcas de IA",
                     "par": par},
                ]
                pares += 1
                print(f"  par {pares}: {ia['html_url']}  <->  {cand['html_url']}")
                break
        if pares < args.n:
            print(f"  só {pares} pares encontrados")

    pd.DataFrame(linhas).to_csv("amostra_dois_grupos.csv", index=False)
    pd.DataFrame(duvidosos).to_csv("casos_duvidosos.csv", index=False)
    print(f"\n{len(linhas) // 2} pares -> amostra_dois_grupos.csv")
    print(f"{len(duvidosos)} casos duvidosos -> casos_duvidosos.csv")


if __name__ == "__main__":
    main()
