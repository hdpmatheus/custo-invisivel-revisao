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
import csv
import os
import random
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from aidev_amostra import SEMENTE, carregar_prs
from config import (
    AGENTES_BRANCH,
    AGENTES_LOGIN,
    AGENTES_TEXTO,
    BOTS_EXTRAS,
    JANELAS,
    TERMOS_TEXTUAIS,
)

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
    """Exclui contas automatizadas e autores sem identificação verificável."""
    if not usuario or not usuario.get("login"):
        return True

    login = usuario["login"].lower()

    return (
        usuario.get("type") == "Bot"
        or login.endswith("[bot]")
        or login.removesuffix("[bot]") in BOTS_EXTRAS
    )


def carregar_exclusoes_manuais():
    """Carrega PRs não elegíveis ao grupo B após conferência manual."""
    caminho = Path(__file__).with_name("exclusoes_manuais.csv")

    if not caminho.is_file():
        raise FileNotFoundError(
            f"Crie {caminho.name} na pasta do projeto antes da coleta."
        )

    exclusoes = {}

    with caminho.open(newline="", encoding="utf-8-sig") as arquivo:
        leitor = csv.DictReader(arquivo)
        colunas = {"url", "decisao", "motivo"}

        if not leitor.fieldnames or not colunas.issubset(leitor.fieldnames):
            raise ValueError(
                f"{caminho.name} deve ter as colunas url,decisao,motivo"
            )

        for numero_linha, linha in enumerate(leitor, start=2):
            url = (linha.get("url") or "").strip().rstrip("/").lower()
            decisao = (linha.get("decisao") or "").strip().lower()
            motivo = (linha.get("motivo") or "").strip()

            if (not url.startswith("https://github.com/")
                    or "/pull/" not in url
                    or decisao not in {"inconclusiva", "excluir"}
                    or not motivo):
                raise ValueError(
                    f"Registro inválido em {caminho.name}, linha {numero_linha}"
                )

            if url in exclusoes:
                raise ValueError(
                    f"URL duplicada em {caminho.name}, linha {numero_linha}"
                )

            exclusoes[url] = (decisao, motivo)

    return exclusoes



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
    # O endpoint de commits da PR retorna, no máximo, 250 commits.
    # Em PRs maiores, não é seguro concluir que não existem sinais de IA.
    if detalhe.get("commits", 0) > 250:
        return "verificação inconclusiva: mais de 250 commits"

    mensagens = []

    for pagina in (1, 2, 3):
        commits = get(
            f"/repos/{repo}/pulls/{numero}/commits",
            per_page=100,
            page=pagina,
        )

        mensagens.extend(c["commit"]["message"] for c in commits)

        if len(commits) < 100:
            break

    texto = (
        (pr_busca.get("title") or "")
        + "\n"
        + (pr_busca.get("body") or "")
        + "\n"
        + "\n".join(mensagens)
    )
    for padrao, agente in AGENTES_TEXTO:
        if m := padrao.search(texto):
            return f"assinatura de agente ({m.group(0)})"
    if m := TERMOS_TEXTUAIS.search(texto):
        return f"menção textual a IA ('{m.group(0)}')"
    return None



def candidatos_no_intervalo(repo, inicio, fim, excluir):
    """Busca todas as páginas no intervalo [inicio, fim), em datas UTC."""
    ultimo = fim - timedelta(days=1)

    q = (
        f"repo:{repo} is:pr "
        f"created:{inicio.isoformat()}..{ultimo.isoformat()}"
    )

    itens = []
    pagina = 1
    total = None

    while True:
        dados = get(
            "/search/issues",
            q=q,
            per_page=100,
            page=pagina,
            sort="created",
            order="asc",
        )

        if dados.get("incomplete_results") is not False:
            raise RuntimeError(
                f"Busca incompleta no GitHub: {repo}, {inicio} a {ultimo}"
            )

        if total is None:
            total = int(dados["total_count"])

            if total > 1000:
                raise RuntimeError(
                    f"Busca excede 1000 resultados em {repo} "
                    f"({inicio} a {ultimo}). "
                    "É necessário dividir o intervalo antes de coletar."
                )

        elif int(dados["total_count"]) != total:
            raise RuntimeError(
                "A contagem da busca mudou durante a paginação"
            )

        lote = dados["items"]
        itens.extend(lote)

        if len(itens) >= total:
            break

        if len(lote) != 100:
            raise RuntimeError(
                "Página incompleta antes do total anunciado pela API"
            )

        pagina += 1

    if len(itens) != total or len({i["number"] for i in itens}) != total:
        raise RuntimeError(
            "Resultados ausentes ou repetidos durante a paginação"
        )

    return sorted(
        [
            i for i in itens
            if i["number"] not in excluir
            and not eh_bot(i.get("user"))
            and inicio <= pd.to_datetime(
                i["created_at"], utc=True
            ).date() < fim
        ],
        key=lambda i: (i["created_at"], i["number"]),
    )


def candidatos_da_janela(repo, janela, excluir):
    """Candidatos do período do piloto: 'antes' ou 'depois'."""
    inicio, fim = JANELAS[janela]
    return candidatos_no_intervalo(repo, inicio, fim, excluir)


def candidatos_do_mes(repo, mes, excluir):
    """Compatibilidade com ampliar.py, que ainda usa meses."""
    inicio = date(mes.year, mes.month, 1)
    fim = date(
        mes.year + (mes.month == 12),
        mes.month % 12 + 1,
        1,
    )
    return candidatos_no_intervalo(repo, inicio, fim, excluir)




def main():
    p = argparse.ArgumentParser()
    p.add_argument(
        "repos",
        nargs="+",
        help="dono/nome de cada repositório",
    )
    p.add_argument(
        "--n",
        type=int,
        default=5,
        help="máximo de pares por repositório e por janela",
    )
    args = p.parse_args()

    if args.n < 1:
        p.error("--n deve ser pelo menos 1")

    if "Authorization" not in SESSAO.headers:
        print(
            "Aviso: sem GITHUB_TOKEN a API permite "
            "poucas requisições por hora.\n"
        )

    exclusoes_manuais = carregar_exclusoes_manuais()
    print(f"Exclusões manuais cadastradas: {len(exclusoes_manuais)}")

    prs = carregar_prs()
    linhas, duvidosos = [], []

    for repo in args.repos:
        do_repo = prs[
            prs.repositorio.str.lower() == repo.lower()
        ]

        if do_repo.empty:
            print(f"{repo}: nenhum PR no AIDev-pop; pulando")
            continue

        excluir = {int(n) for n in do_repo["number"]}
        usados = set()

        for janela in ("antes", "depois"):
            inicio, fim = JANELAS[janela]
            datas = do_repo["created_at"].dt.date

            elegiveis = do_repo[
                (datas >= inicio) & (datas < fim)
            ]

            if elegiveis.empty:
                print(
                    f"{repo} / {janela}: "
                    "sem PRs com IA nessa janela"
                )
                continue


            candidatos = candidatos_da_janela(repo, janela, excluir)

            candidatos_validos = []

            for cand in candidatos:
                chave = cand["html_url"].rstrip("/").lower()

                if chave in exclusoes_manuais:
                    decisao, motivo = exclusoes_manuais[chave]

                    duvidosos.append({
                        "url": cand["html_url"],
                        "repositorio": repo,
                        "data_criacao": cand["created_at"][:10],
                        "periodo": janela,
                        "criterio": f"triagem manual ({decisao}): {motivo}",
                    })
                else:
                    candidatos_validos.append(cand)

            candidatos = candidatos_validos

            random.Random(
                f"{SEMENTE}|{repo.lower()}|{janela}"
            ).shuffle(candidatos)


            pares = 0

            for _, ia in elegiveis.sample(
                frac=1, random_state=SEMENTE
            ).iterrows():

                if pares >= args.n:
                    break

                for cand in candidatos:
                    if cand["number"] in usados:
                        continue

                    usados.add(cand["number"])

                    criterio = marca_de_ia(
                        repo, cand["number"], cand
                    )

                    if criterio:
                        duvidosos.append({
                            "url": cand["html_url"],
                            "repositorio": repo,
                            "data_criacao": cand["created_at"][:10],
                            "periodo": janela,
                            "criterio": criterio,
                        })
                        continue

                    par = f"{repo}#{ia['number']}"

                    linhas += [
                        {
                            "pr_id": ia["id"],
                            "url": ia["html_url"],
                            "repositorio": repo,
                            "data_criacao":
                                f"{ia['created_at']:%Y-%m-%d}",
                            "periodo": janela,
                            "grupo": "ia_identificada",
                            "agente": ia["agent"],
                            "fonte": "AIDev-pop",
                            "criterio_classificacao":
                                f"rótulo do AIDev: agente={ia['agent']}",
                            "par": par,
                        },
                        {
                            "pr_id": cand["id"],
                            "url": cand["html_url"],
                            "repositorio": repo,
                            "data_criacao": cand["created_at"][:10],
                            "periodo": janela,
                            "grupo": "sem_ia_identificada",
                            "agente": "",
                            "fonte":
                                "API do GitHub (mesmo projeto e janela)",
                            "criterio_classificacao":
                                "fora do AIDev-pop, conta não bot, "
                                "sem sinais encontrados",
                            "par": par,
                        },
                    ]

                    pares += 1

                    print(
                        f"  {repo} / {janela} / par {pares}: "
                        f"{ia['html_url']} <-> {cand['html_url']}"
                    )
                    break

            print(
                f"{repo} / {janela}: "
                f"{pares} pares encontrados"
            )

    pd.DataFrame(linhas).to_csv(
        "amostra_piloto.csv", index=False
    )
    pd.DataFrame(
        duvidosos,
        columns=["url", "repositorio", "data_criacao", "periodo", "criterio"],
    ).to_csv("casos_duvidosos_piloto.csv", index=False)

    print(
        f"\n{len(linhas) // 2} pares -> amostra_piloto.csv"
    )
    print(
        f"{len(duvidosos)} casos duvidosos "
        "-> casos_duvidosos_piloto.csv"
    )



if __name__ == "__main__":
    main()
