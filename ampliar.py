"""Ampliação da amostra: pares IA x sem IA em vários repositórios, distribuídos
ao longo do tempo.

Passo 1 - escolher os repositórios (gera repositorios.txt, que vocês revisam):
    python ampliar.py selecionar --n 25

Passo 2 - formar os pares (precisa do token; pode interromper e rodar de novo,
ele continua de onde parou):
    python ampliar.py coletar --por-trimestre 3

Passo 3 - resumo do que já foi coletado (não usa a API):
    python ampliar.py resumo

Depois: python metricas_pares.py --entrada amostra_ampliada.csv --saida metricas_ampliada.csv

Para cada repositório e cada trimestre, sorteia até N PRs do AIDev e, para cada
um, procura um PR do mesmo repositório e mês fora do AIDev, aberto por humano e
sem marcas de IA. PRs com marca de IA vão para duvidosos_ampliada.csv.
"""
import argparse
import os

import pandas as pd

import grupo_comparacao as gc
from aidev_amostra import SEMENTE, carregar_prs

LISTA = "repositorios.txt"
SAIDA = "amostra_ampliada.csv"
DUVIDOSOS = "duvidosos_ampliada.csv"
SEM_PAR = "ia_sem_par.csv"


def anexar(caminho, linhas):
    if linhas:
        pd.DataFrame(linhas).to_csv(caminho, mode="a", index=False,
                                    header=not os.path.exists(caminho))


def ler(caminho):
    return pd.read_csv(caminho) if os.path.exists(caminho) else pd.DataFrame()


def numero(url):
    return int(str(url).rstrip("/").split("/")[-1])


# --------------------------------------------------------------------------- #
def selecionar(args):
    c = pd.read_csv("repositorios_candidatos.csv")
    c["primeiro"] = pd.to_datetime(c["primeiro"], utc=True)
    c["ultimo"] = pd.to_datetime(c["ultimo"], utc=True)
    f = c[c.language.isin(["Python", "TypeScript"])
          & (c.prs_agentes >= args.min_prs)
          & (c.agentes >= args.min_agentes)
          & (c.stars >= args.min_estrelas)
          & (c.primeiro <= pd.Timestamp(args.ativo_desde, tz="UTC"))
          & (c.ultimo >= pd.Timestamp(args.ativo_ate, tz="UTC"))]
    f = f.sort_values("stars", ascending=False).head(args.n)
    with open(LISTA, "w") as arq:
        arq.write("# Um repositório por linha. Apaguem ou comentem (#) os que não servem.\n")
        arq.write(f"# Critérios: Python/TS, >= {args.min_prs} PRs de agentes, >= {args.min_agentes} agentes,"
                  f" >= {args.min_estrelas} estrelas, agentes de {args.ativo_desde} até {args.ativo_ate}\n")
        for _, r in f.iterrows():
            arq.write(f"{r.repositorio:45} # {r.language}, {int(r.stars)} estrelas, "
                      f"{r.prs_agentes} PRs de agentes, {r.agentes} agentes\n")
    print(f"{len(f)} repositórios -> {LISTA}")
    print(open(LISTA).read())


# --------------------------------------------------------------------------- #
def coletar(args):
    if "Authorization" not in gc.SESSAO.headers:
        raise SystemExit("Defina a variável de ambiente GITHUB_TOKEN.")
    repos = [l.split("#")[0].strip() for l in open(LISTA)]
    repos = [r for r in repos if r]

    # Estado salvo: o que já foi tentado e quais PRs humanos já foram examinados
    feitos, duv, sem = ler(SAIDA), ler(DUVIDOSOS), ler(SEM_PAR)
    tentados = set()
    if len(feitos):
        tentados |= set(feitos[feitos.grupo == "ia_identificada"].url)
    if len(sem):
        tentados |= set(sem.url)
    examinados = {}
    for tab, col in ((feitos[feitos.grupo == "sem_ia_identificada"] if len(feitos) else feitos, "url"),
                     (duv, "url")):
        for _, r in tab.iterrows():
            examinados.setdefault(r.repositorio.lower(), set()).add(numero(r[col]))

    prs = carregar_prs()
    for i, repo in enumerate(repos, 1):
        do_repo = prs[prs.repositorio.str.lower() == repo.lower()].copy()
        if do_repo.empty:
            print(f"[{i}/{len(repos)}] {repo}: não está no AIDev-pop; pulando")
            continue
        do_repo["trimestre"] = do_repo.created_at.dt.tz_localize(None).dt.to_period("Q").astype(str)
        sorteio = (do_repo.sample(frac=1, random_state=SEMENTE)
                          .groupby("trimestre").head(args.por_trimestre)
                          .sort_values("created_at"))
        sorteio = sorteio[~sorteio.html_url.isin(tentados)]
        print(f"[{i}/{len(repos)}] {repo}: {len(sorteio)} PRs com IA a parear")
        excluir = set(do_repo["number"])
        usados = examinados.setdefault(repo.lower(), set())
        candidatos_mes = {}
        pares = 0
        try:
            for _, ia in sorteio.iterrows():
                chave = (ia.created_at.year, ia.created_at.month)
                if chave not in candidatos_mes:
                    candidatos_mes[chave] = gc.candidatos_do_mes(repo, ia.created_at, excluir)
                par, duvidosos = None, []
                for cand in candidatos_mes[chave]:
                    if cand["number"] in usados:
                        continue
                    usados.add(cand["number"])
                    criterio = gc.marca_de_ia(repo, cand["number"], cand)
                    if criterio:
                        duvidosos.append({"url": cand["html_url"], "repositorio": repo,
                                          "data_criacao": cand["created_at"][:10], "criterio": criterio})
                        continue
                    par = cand
                    break
                anexar(DUVIDOSOS, duvidosos)
                rotulo = f"{repo}#{ia['number']}"
                if par is None:
                    anexar(SEM_PAR, [{"url": ia.html_url, "repositorio": repo,
                                      "data_criacao": f"{ia.created_at:%Y-%m-%d}",
                                      "motivo": "nenhum PR humano limpo no mesmo mês"}])
                    continue
                anexar(SAIDA, [
                    {"pr_id": ia["id"], "url": ia.html_url, "repositorio": repo,
                     "data_criacao": f"{ia.created_at:%Y-%m-%d}", "trimestre": ia.trimestre,
                     "grupo": "ia_identificada", "agente": ia.agent, "fonte": "AIDev-pop v5",
                     "criterio_classificacao": f"rótulo do AIDev: agente={ia.agent}", "par": rotulo},
                    {"pr_id": par["id"], "url": par["html_url"], "repositorio": repo,
                     "data_criacao": par["created_at"][:10], "trimestre": ia.trimestre,
                     "grupo": "sem_ia_identificada", "agente": "",
                     "fonte": "API do GitHub (mesmo repositório e mês)",
                     "criterio_classificacao": "fora do AIDev, autor humano, sem marcas de IA",
                     "par": rotulo},
                ])
                pares += 1
        except Exception as e:  # um repositório com problema não para a coleta toda
            print(f"  erro em {repo}: {e}; seguindo para o próximo")
        print(f"  {pares} pares novos")
    resumo(args)


# --------------------------------------------------------------------------- #
def resumo(_args=None):
    feitos, duv, sem = ler(SAIDA), ler(DUVIDOSOS), ler(SEM_PAR)
    if not len(feitos):
        print("Nenhum par coletado ainda.")
        return
    ia = feitos[feitos.grupo == "ia_identificada"]
    print(f"\n=== {len(ia)} pares em {ia.repositorio.nunique()} repositórios ===\n")
    print("Pares por trimestre:")
    print(ia.trimestre.value_counts().sort_index().to_string())
    print("\nPares por agente:")
    print(ia.agente.value_counts().to_string())
    print("\nPares por repositório:")
    print(ia.repositorio.value_counts().to_string())
    print(f"\nPRs com IA sem par no mesmo mês: {len(sem)}")
    if len(duv):
        tipo = duv.criterio.str.split(" \\(").str[0]
        examinados = len(duv) + len(ia)
        print(f"\nPRs humanos examinados: {examinados}; com marca de IA: {len(duv)}"
              f" ({100 * len(duv) / examinados:.1f}%)")
        print(tipo.value_counts().to_string())


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("selecionar")
    s.add_argument("--n", type=int, default=25)
    s.add_argument("--min-prs", type=int, default=40)
    s.add_argument("--min-agentes", type=int, default=2)
    s.add_argument("--min-estrelas", type=int, default=1000)
    s.add_argument("--ativo-desde", default="2025-06-30",
                   help="primeiro PR de agente até esta data")
    s.add_argument("--ativo-ate", default="2026-01-01",
                   help="último PR de agente depois desta data")
    c = sub.add_parser("coletar")
    c.add_argument("--por-trimestre", type=int, default=3)
    sub.add_parser("resumo")
    args = p.parse_args()
    {"selecionar": selecionar, "coletar": coletar, "resumo": resumo}[args.cmd](args)


if __name__ == "__main__":
    main()
