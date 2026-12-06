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

PRINCIPAIS = [
    "revisoes_humanas",
    "comentarios_codigo_humanos",
]

SECUNDARIAS = [
    "mensagens_revisao_humanas",
    "linhas_alteradas",
    "arquivos_alterados",
]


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



def obter(con, token, repo, numero, atualizar=False):
    """Utiliza o cache ou consulta novamente a API."""

    if not atualizar:
        linha = con.execute(
            "SELECT json FROM prs WHERE repo=? AND numero=?",
            (repo, numero),
        ).fetchone()

        if linha:
            return json.loads(linha[0])

    pr = baixar_pr(token, repo, numero)

    con.execute(
        "INSERT OR REPLACE INTO prs VALUES (?, ?, ?, ?)",
        (repo, numero, pr["createdAt"], json.dumps(pr)),
    )
    con.commit()

    return pr




def resumo(df):
    if df.empty:
        print("Nenhuma PR com métricas coletadas.")
        return

    print("\n=== Resumo exploratório por grupo ===\n")

    print("PRs por grupo e desfecho:")
    print(
        pd.crosstab(df.grupo, df.desfecho).to_string()
    )

    validas = df[df["revisoes_incompletas"] == False].copy()

    print(f"\nPRs com revisões completas: {len(validas)}/{len(df)}")

    print(
        "PRs com comentários completos:",
        int((df["comentarios_incompletos"] == False).sum()),
        "/",
        len(df),
    )

    if not validas.empty:
        print("\nMedianas de revisão humana:")
        colunas = PRINCIPAIS + [
            "mensagens_revisao_humanas"
        ]

        print(
            validas.groupby("grupo")[colunas]
            .median()
            .T.to_string()
        )

        print("\nPRs com ao menos uma revisão humana formal:")

        for grupo, bloco in validas.groupby("grupo"):
            quantidade = int(
                bloco["com_revisao_humana"].sum()
            )
            total = len(bloco)
            percentual = 100 * quantidade / total

            print(
                f"  {grupo}: {quantidade}/{total} "
                f"({percentual:.1f}%)"
            )

    print("\nCaracterísticas de tamanho:")
    print(
        df.groupby("grupo")[
            ["linhas_alteradas", "arquivos_alterados"]
        ].median().T.to_string()
    )

    # Divergências da heurística são informativas.
    # Não alteram automaticamente o grupo definido pelo AIDev.
    discord = df[
        df.grupo_heuristica_ok == False
    ]

    print(
        f"\nDivergências da heurística: {len(discord)}"
    )

    for _, r in discord.iterrows():
        print(
            f"  {r.repo}#{r.numero}: "
            f"amostra={r.grupo}, "
            f"heurística={r.grupo_heuristica}"
        )




def main():
    p = argparse.ArgumentParser()

    p.add_argument(
        "--entrada",
        default="amostra_piloto.csv",
    )
    p.add_argument(
        "--saida",
        default="metricas_piloto.csv",
    )
    p.add_argument(
        "--atualizar-cache",
        action="store_true",
        help="consulta novamente a API do GitHub",
    )

    args = p.parse_args()

    token = os.environ.get("GITHUB_TOKEN")

    if not token:
        sys.exit(
            "Defina a variável de ambiente GITHUB_TOKEN."
        )

    amostra = pd.read_csv(args.entrada)
    con = abrir_banco()

    linhas = []
    falhas = []

    for i, a in amostra.iterrows():
        numero = int(
            str(a.url).rstrip("/").split("/")[-1]
        )

        print(
            f"[{i + 1}/{len(amostra)}] "
            f"{a.repositorio}#{numero}"
        )

        try:
            pr = obter(
                con,
                token,
                a.repositorio,
                numero,
                atualizar=args.atualizar_cache,
            )

            if pr is None:
                raise ValueError(
                    "PR não retornada pela API"
                )

            m = calcular(a.repositorio, pr)

            if "periodo" in amostra.columns and m["periodo"] != a.periodo:
                raise ValueError(
                    f"Período divergente: "
                    f"amostra={a.periodo}, "
                    f"API={m['periodo']}"
                )

        except Exception as e:
            print(
                f"  erro: {e}; registrando falha"
            )

            falhas.append({
                "url": a.url,
                "repo": a.repositorio,
                "numero": numero,
                "erro": str(e),
            })

            continue

        # Preserva os grupos definidos durante a amostragem.
        m["grupo_heuristica"] = m["grupo"]
        m["grupo"] = a.grupo

        m["grupo_heuristica_ok"] = (
            m["grupo_heuristica"] == "ia_agente"
            if a.grupo == "ia_identificada"
            else m["grupo_heuristica"] == "sem_ia"
        )

        m["agente"] = (
            a.agente if isinstance(a.agente, str)
            else ""
        )

        m["par"] = a.par
        linhas.append(m)

    con.close()

    df = pd.DataFrame(linhas)

    df.to_csv(
        args.saida,
        index=False,
    )

    pd.DataFrame(
        falhas,
        columns=["url", "repo", "numero", "erro"],
    ).to_csv(
        "falhas_metricas_piloto.csv",
        index=False,
    )

    print(
        f"\n{len(df)} PRs -> {args.saida}"
    )
    print(
        f"Falhas na coleta das métricas: {len(falhas)}"
    )

    resumo(df)



if __name__ == "__main__":
    main()