"""Etapa 5 (métricas): lê os PRs brutos do SQLite, rotula cada um e calcula as
métricas da Seção 3.6. Gera metricas.csv, uma linha por PR.

Uso:
    python metricas.py                 (todos os repositórios do banco)
    python metricas.py --repo pallets/flask
"""
import argparse
import json
import sqlite3
from datetime import datetime, timedelta

import pandas as pd

from config import DB_PATH, DIAS_OBSERVACAO, JANELAS, TIPOS
from rotulagem import eh_bot, login_de, rotular


def dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def horas(a, b):
    return round((b - a).total_seconds() / 3600, 2) if a and b else None



def periodo_de(criado):
    """Classifica a PR conforme a data de criação (UTC)."""

    d = criado.date()

    for nome, (inicio, fim) in JANELAS.items():
        if inicio <= d < fim:
            return nome

    return None



def tipo_de(titulo):
    for nome, padrao in TIPOS:
        if padrao.search(titulo or ""):
            return nome
    return "funcionalidade_ou_outro"


def calcular(repo, pr):
    grupo, agente, evidencia = rotular(pr)
    criado = dt(pr["createdAt"])
    limite_observacao = criado + timedelta(days=DIAS_OBSERVACAO)
    fim = dt(pr["mergedAt"]) or dt(pr["closedAt"])

    # Quem NÃO conta como revisor: só a conta que abriu o PR. Em PRs abertos por
    # agente, quem acionou o agente e depois revisa conta como revisor: esse
    # trabalho de verificação é justamente o que o estudo mede (decisão do piloto).
    autores = {login_de(pr.get("author"))}

    def humano_externo(ator):
        return not eh_bot(ator) and login_de(ator) not in autores

    revisoes = [r for r in pr["reviews"]["nodes"]
                if r["submittedAt"] and r["state"] != "PENDING" and humano_externo(r["author"])]
    revisoes.sort(key=lambda r: r["submittedAt"])


    # Revisões humanas nos primeiros 30 dias após a criação.
    # As métricas antigas continuam usando o histórico completo.
    revisoes_piloto = [
        r for r in revisoes
        if criado <= dt(r["submittedAt"]) < limite_observacao
    ]

    # Verifica se todas as revisões foram retornadas pela API.
    revisoes_incompletas = (
        pr["reviews"]["totalCount"] > len(pr["reviews"]["nodes"])
    )

    # Número de revisões humanas dentro da janela.
    numero_revisoes = (
        None if revisoes_incompletas else len(revisoes_piloto)
    )

    # Mensagens gerais das revisões humanas.
    mensagens_revisao = (
        None if revisoes_incompletas
        else sum(
            bool((r["body"] or "").strip())
            for r in revisoes_piloto
        )
    )

    # Verifica se todos os comentários foram retornados.
    comentarios_incompletos = revisoes_incompletas or any(
        "nodes" not in r["comments"]
        or r["comments"]["totalCount"] > len(r["comments"]["nodes"])
        for r in revisoes_piloto
    )

    # Comentários no código criados dentro da janela de 30 dias.
    comentarios_codigo = (
        None if comentarios_incompletos
        else sum(
            1
            for r in revisoes_piloto
            for c in r["comments"]["nodes"]
            if c and c.get("createdAt")
            and criado <= dt(c["createdAt"]) < limite_observacao
        )
    )


    # O relógio começa quando o PR fica pronto para revisão (rascunhos de agentes)
    prontos = [dt(n["createdAt"]) for n in pr["timelineItems"]["nodes"] if n]
    inicio = min(prontos) if prontos else criado

    primeira = dt(revisoes[0]["submittedAt"]) if revisoes else None
    comentarios = sum(r["comments"]["totalCount"] + (1 if (r["body"] or "").strip() else 0)
                      for r in revisoes)
    commits_pos = (sum(1 for n in pr["commits"]["nodes"]
                       if dt(n["commit"]["committedDate"]) > primeira) if primeira else 0)

    if pr["mergedAt"]:
        desfecho = "mesclado"
    elif pr["closedAt"]:
        desfecho = "fechado_sem_merge"
    else:
        desfecho = "aberto"

    return {
        "repo": repo, "numero": pr["number"], "url": pr["url"], "titulo": pr["title"],
        "criado": pr["createdAt"], "mes": pr["createdAt"][:7], "periodo": periodo_de(criado),
        "grupo": grupo, "agente": agente, "evidencia": evidencia,
        "desfecho": desfecho,
        "nunca_pronto": pr["isDraft"] and desfecho != "mesclado",

        "sem_revisao_externa": (
            None if revisoes_incompletas else not revisoes
        ),


        # Indicadores do piloto: observação de 30 dias.
        "dias_observacao": DIAS_OBSERVACAO,
        "limite_observacao_utc": limite_observacao.isoformat(),
        "revisoes_incompletas": revisoes_incompletas,
        "comentarios_incompletos": comentarios_incompletos,
        "revisoes_humanas": numero_revisoes,
        "comentarios_codigo_humanos": comentarios_codigo,
        "mensagens_revisao_humanas": mensagens_revisao,
        "com_revisao_humana": (
            None if revisoes_incompletas else bool(revisoes_piloto)
        ),


        # Indicadores anteriores, mantidos por compatibilidade
        "comentarios_revisao": (
            None if revisoes_incompletas else comentarios
        ),
        "commits_apos_1a_revisao": commits_pos,

        "horas_revisao_ativa": horas(primeira, fim),
        # secundárias
        "horas_ate_1a_revisao": horas(inicio, primeira),
        "revisores_distintos": len({login_de(r["author"]) for r in revisoes}),
        "aprovado_sem_comentarios": any(r["state"] == "APPROVED" for r in revisoes) and comentarios == 0,
        "comentarios_conversa": sum(1 for c in pr["comments"]["nodes"] if humano_externo(c["author"])),
        # controles
        "linhas_alteradas": pr["additions"] + pr["deletions"],
        "arquivos_alterados": pr["changedFiles"],
        "tipo": tipo_de(pr["title"]),
        "primeira_contribuicao": (None if eh_bot(pr.get("author"))
                                  else pr["authorAssociation"] in ("FIRST_TIME_CONTRIBUTOR", "FIRST_TIMER")),
        # aviso: listas com mais de 100 itens foram cortadas pela consulta
        "truncado": any(pr[k]["totalCount"] > 100 for k in ("commits", "reviews", "comments")),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--repo")
    p.add_argument("--saida", default="metricas.csv")
    args = p.parse_args()

    con = sqlite3.connect(DB_PATH)
    sql, params = "SELECT repo, json FROM prs", ()
    if args.repo:
        sql, params = sql + " WHERE repo = ?", (args.repo,)
    linhas = [calcular(repo, json.loads(j)) for repo, j in con.execute(sql, params)]
    con.close()

    df = pd.DataFrame(linhas)
    df.to_csv(args.saida, index=False)
    print(f"{len(df)} PRs -> {args.saida}\n")
    print(df.groupby(["periodo", "grupo"], dropna=False).size().unstack(fill_value=0))


if __name__ == "__main__":
    main()