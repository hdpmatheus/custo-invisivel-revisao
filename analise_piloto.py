"""Análise descritiva do piloto: PRs pareadas, antes/depois, observação de 30 dias.

Não realiza inferência causal nem testes de significância.
"""
from pathlib import Path

import pandas as pd

PERIODOS = ("antes", "depois")
GRUPOS = ("ia_identificada", "sem_ia_identificada")
CONTAGENS = (
    "revisoes_humanas",
    "comentarios_codigo_humanos",
    "mensagens_revisao_humanas",
    "linhas_alteradas",
    "arquivos_alterados",
)
CAMPOS = {
    "repo", "numero", "par", "periodo", "grupo", "desfecho",
    "dias_observacao", "revisoes_incompletas", "comentarios_incompletos",
    "com_revisao_humana", *CONTAGENS,
}


def ler_booleanos(serie, nome):
    valores = serie.astype("string").str.lower().str.strip()
    convertidos = valores.map({"true": True, "false": False})
    if convertidos.isna().any():
        raise ValueError(f"Campo {nome} contém valores booleanos ausentes ou inválidos.")
    return convertidos.astype(bool)


def preparar_piloto(caminho):
    df = pd.read_csv(caminho)
    faltantes = CAMPOS - set(df.columns)
    if faltantes:
        raise ValueError(f"Colunas ausentes: {sorted(faltantes)}")
    if df.empty:
        raise ValueError("O CSV não contém PRs.")
    if df[["repo", "numero", "par", "periodo", "grupo"]].isna().any().any():
        raise ValueError("Há campos de identificação vazios.")
    if df.duplicated(["repo", "numero"]).any():
        raise ValueError("Uma mesma PR aparece mais de uma vez.")
    if not df.periodo.isin(PERIODOS).all() or not df.grupo.isin(GRUPOS).all():
        raise ValueError("Período ou grupo fora do recorte antes/depois do piloto.")
    if not df.desfecho.isin(["mesclado", "fechado_sem_merge", "aberto"]).all():
        raise ValueError("Desfecho de PR desconhecido.")
    if not (pd.to_numeric(df.dias_observacao, errors="coerce") == 30).all():
        raise ValueError("Todas as PRs devem ter janela de observação de 30 dias.")

    for nome in ("revisoes_incompletas", "comentarios_incompletos", "com_revisao_humana"):
        df[nome] = ler_booleanos(df[nome], nome)
    if df[["revisoes_incompletas", "comentarios_incompletos"]].any().any():
        raise ValueError("Há dados incompletos. Verifique as PRs antes da análise.")

    for nome in CONTAGENS:
        df[nome] = pd.to_numeric(df[nome], errors="coerce")
        if df[nome].isna().any() or (df[nome] < 0).any():
            raise ValueError(f"Campo {nome}: valores ausentes, inválidos ou negativos.")
    if not (df.com_revisao_humana == (df.revisoes_humanas > 0)).all():
        raise ValueError("Indicador de revisão contradiz a contagem de revisões.")

    for par, linhas in df.groupby("par"):
        if (len(linhas) != 2 or set(linhas.grupo) != set(GRUPOS)
                or linhas.repo.nunique() != 1 or linhas.periodo.nunique() != 1):
            raise ValueError(f"Par incompleto ou inconsistente: {par}")
    presentes = set(zip(df.periodo, df.grupo))
    esperados = {(p, g) for p in PERIODOS for g in GRUPOS}
    if presentes != esperados:
        raise ValueError("É necessário haver PRs dos dois grupos nos dois períodos.")
    return df


def descrever(df):
    linhas = []
    for periodo in PERIODOS:
        for grupo in GRUPOS:
            g = df[(df.periodo == periodo) & (df.grupo == grupo)]
            linhas.append({
                "periodo": periodo, "grupo": grupo, "n_prs": len(g),
                "n_revisadas": int(g.com_revisao_humana.sum()),
                "pct_revisadas": 100 * g.com_revisao_humana.mean(),
                "revisoes_total": int(g.revisoes_humanas.sum()),
                "revisoes_media": g.revisoes_humanas.mean(),
                "revisoes_mediana": g.revisoes_humanas.median(),
                "revisoes_q1": g.revisoes_humanas.quantile(.25),
                "revisoes_q3": g.revisoes_humanas.quantile(.75),
                "comentarios_total": int(g.comentarios_codigo_humanos.sum()),
                "comentarios_mediana": g.comentarios_codigo_humanos.median(),
                "comentarios_q1": g.comentarios_codigo_humanos.quantile(.25),
                "comentarios_q3": g.comentarios_codigo_humanos.quantile(.75),
                "mensagens_mediana": g.mensagens_revisao_humanas.median(),
                "linhas_mediana": g.linhas_alteradas.median(),
                "arquivos_mediana": g.arquivos_alterados.median(),
                "n_mescladas": int((g.desfecho == "mesclado").sum()),
                "pct_mescladas": 100 * (g.desfecho == "mesclado").mean(),
                "n_fechadas_sem_merge": int((g.desfecho == "fechado_sem_merge").sum()),
                "n_abertas": int((g.desfecho == "aberto").sum()),
            })
    return pd.DataFrame(linhas)


def diferencas(descritivo):
    x = descritivo.set_index(["periodo", "grupo"])
    metricas = [
        ("pct_revisadas", "pontos percentuais"),
        ("revisoes_mediana", "revisões por PR"),
        ("revisoes_media", "revisões por PR"),
        ("comentarios_mediana", "comentários por PR"),
        ("linhas_mediana", "linhas por PR"),
        ("pct_mescladas", "pontos percentuais; desfecho observado na coleta"),
    ]
    resultado = []
    for metrica, unidade in metricas:
        a0 = x.loc[("antes", GRUPOS[0]), metrica]
        b0 = x.loc[("antes", GRUPOS[1]), metrica]
        a1 = x.loc[("depois", GRUPOS[0]), metrica]
        b1 = x.loc[("depois", GRUPOS[1]), metrica]
        resultado.append({
            "metrica": metrica, "unidade": unidade,
            "ia_antes": a0, "sem_ia_antes": b0,
            "diferenca_antes_ia_menos_sem": a0 - b0,
            "ia_depois": a1, "sem_ia_depois": b1,
            "diferenca_depois_ia_menos_sem": a1 - b1,
            "mudanca_da_diferenca": (a1 - b1) - (a0 - b0),
        })
    return pd.DataFrame(resultado)


def resumir_pares(df):
    linhas = []
    for par, g in df.groupby("par"):
        pos = g.set_index("grupo")
        a, b = pos.loc[GRUPOS[0]], pos.loc[GRUPOS[1]]
        linhas.append({
            "par": par, "repo": a.repo, "periodo": a.periodo,
            "numero_ia": a.numero, "numero_sem_ia": b.numero,
            "revisoes_ia": a.revisoes_humanas, "revisoes_sem_ia": b.revisoes_humanas,
            "dif_revisoes_ia_menos_sem": a.revisoes_humanas - b.revisoes_humanas,
            "comentarios_ia": a.comentarios_codigo_humanos,
            "comentarios_sem_ia": b.comentarios_codigo_humanos,
            "dif_comentarios_ia_menos_sem": a.comentarios_codigo_humanos - b.comentarios_codigo_humanos,
            "revisada_ia": bool(a.com_revisao_humana),
            "revisada_sem_ia": bool(b.com_revisao_humana),
            "linhas_ia": a.linhas_alteradas, "linhas_sem_ia": b.linhas_alteradas,
            "desfecho_ia": a.desfecho, "desfecho_sem_ia": b.desfecho,
        })
    return pd.DataFrame(linhas).sort_values(["periodo", "repo", "par"])


def executar(caminho, pasta="resultados"):
    df = preparar_piloto(caminho)
    descritivo = descrever(df)
    comparacao = diferencas(descritivo)
    pares = resumir_pares(df)
    destino = Path(pasta)
    destino.mkdir(parents=True, exist_ok=True)
    descritivo.to_csv(destino / "piloto_descritivo.csv", index=False)
    comparacao.to_csv(destino / "piloto_diferencas.csv", index=False)
    pares.to_csv(destino / "piloto_pares.csv", index=False)

    print(f"\nPILOTO: {len(df)} PRs, {len(pares)} pares; observação de 30 dias")
    print("\n=== Descritivo por período e grupo ===")
    cols = ["periodo", "grupo", "n_prs", "n_revisadas", "pct_revisadas",
            "revisoes_mediana", "comentarios_mediana", "linhas_mediana", "n_mescladas"]
    print(descritivo[cols].round(2).to_string(index=False))
    print("\n=== Diferença IA menos sem IA; mudança depois menos antes ===")
    cols = ["metrica", "diferenca_antes_ia_menos_sem",
            "diferenca_depois_ia_menos_sem", "mudanca_da_diferenca"]
    print(comparacao[cols].round(2).to_string(index=False))
    print("\n=== Concentração de comentários (5 maiores PRs) ===")
    cols = ["repo", "numero", "periodo", "grupo", "comentarios_codigo_humanos"]
    print(df.nlargest(5, "comentarios_codigo_humanos")[cols].to_string(index=False))
    print(f"\nCSV gerados em {destino}/: piloto_descritivo.csv, piloto_diferencas.csv, piloto_pares.csv")
    print("Análise descritiva: não estabelece causalidade nem significância estatística.")
    return descritivo, comparacao, pares
