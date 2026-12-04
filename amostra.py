"""Amostragem a partir de metricas.csv.

    python amostra.py ficha --avaliadores 4 --por-avaliador 10
        Piloto (3.8): gera uma ficha por colega, com PRs misturados e SEM o rótulo
        da heurística, e um gabarito para o grupo. Cada PR aparece em 2 fichas,
        para dar para calcular a concordância entre colegas também.

    python amostra.py parear
        Estudo completo (3.5): para cada PR com IA, sorteia um PR sem IA do mesmo
        repositório e mês. Gera amostra_pareada.csv.
"""
import argparse

import pandas as pd

SEMENTE = 42  # sorteios reproduzíveis
GRUPOS_IA = ("ia_agente", "ia_textual_candidato")


def elegiveis(df):
    return df[(df.desfecho != "aberto") & (~df.nunca_pronto)
              & df.periodo.notna() & (df.periodo != "transicao")
              & (df.grupo != "excluido_bot")]


def ficha(df, avaliadores, por_avaliador):
    total = avaliadores * por_avaliador // 2  # cada PR vai para 2 avaliadores
    ia = df[df.grupo.isin(GRUPOS_IA)]
    sem = df[df.grupo == "sem_ia"]
    n_ia = min(len(ia), total // 2)
    escolhidos = pd.concat([ia.sample(n_ia, random_state=SEMENTE),
                            sem.sample(min(len(sem), total - n_ia), random_state=SEMENTE)])
    escolhidos = escolhidos.sample(frac=1, random_state=SEMENTE).reset_index(drop=True)
    escolhidos.insert(0, "id", [f"PR{i + 1:03d}" for i in range(len(escolhidos))])

    for a in range(avaliadores):
        # avaliador a recebe os blocos a e a+1 (circular): cada PR em 2 fichas
        idx = [i for i in range(len(escolhidos))
               if (i % avaliadores) in (a, (a - 1) % avaliadores)]
        f = escolhidos.loc[idx, ["id", "url", "titulo"]].copy()
        f["rotulo"] = ""       # preencher: ia / sem_ia / duvida
        f["observacao"] = ""
        f.to_csv(f"ficha_avaliador_{a + 1}.csv", index=False)

    g = escolhidos[["id", "url", "grupo", "agente", "evidencia"]].copy()
    g["rotulo"] = ""  # o grupo preenche à mão, sem olhar a coluna 'grupo' antes
    g.to_csv("gabarito_grupo.csv", index=False)
    print(f"{len(escolhidos)} PRs ({n_ia} marcados como IA) em {avaliadores} fichas")


def parear(df):
    ia = df[df.grupo.isin(GRUPOS_IA)]
    sem = df[df.grupo == "sem_ia"].sample(frac=1, random_state=SEMENTE)
    usados, pares, sem_par = set(), [], 0
    for _, pr in ia.iterrows():
        cand = sem[(sem.repo == pr.repo) & (sem.mes == pr.mes) & (~sem.index.isin(usados))]
        if cand.empty:
            sem_par += 1
            continue
        usados.add(cand.index[0])
        pares += [pr.to_dict() | {"par": len(pares) // 2},
                  cand.iloc[0].to_dict() | {"par": len(pares) // 2}]
    out = pd.DataFrame(pares)
    out.to_csv("amostra_pareada.csv", index=False)
    print(f"{len(out) // 2} pares; {sem_par} PRs com IA ficaram sem par no mesmo mês")
    if len(out):
        print(out.groupby(["periodo", "grupo"]).size().unstack(fill_value=0))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("ficha")
    f.add_argument("--avaliadores", type=int, default=4)
    f.add_argument("--por-avaliador", type=int, default=10)
    sub.add_parser("parear")
    p.add_argument("--entrada", default="metricas.csv")
    args = p.parse_args()

    df = elegiveis(pd.read_csv(args.entrada))
    if args.cmd == "ficha":
        ficha(df, args.avaliadores, args.por_avaliador)
    else:
        parear(df)


if __name__ == "__main__":
    main()
