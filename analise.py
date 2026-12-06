"""Análise estatística (Seção 3.7): PRs com IA x sem IA, por período.

Uso:
    pip install scipy statsmodels matplotlib
    python analise.py                                   (períodos por semestre)
    python analise.py --periodo trimestre
    python analise.py --periodo marcos                  (usa PERIODOS do config.py)
    python analise.py --excluir pytorch/pytorch outro/repo

Duas partes, como na metodologia:
  A) Todos os PRs finalizados -> desfecho (mesclado?) e PRs sem revisão externa (QP3)
  B) Só PRs com revisão externa -> esforço de revisão (QP1 e QP2)
Saídas na pasta resultados/: tabelas .csv, regressoes.txt e gráficos .png.
"""
import argparse
import os
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402
import statsmodels.formula.api as smf  # noqa: E402
from scipy.stats import mannwhitneyu  # noqa: E402
from statsmodels.stats.multitest import multipletests  # noqa: E402

from metricas import periodo_de  # noqa: E402

warnings.filterwarnings("ignore")
PASTA = "resultados"
ESFORCO = {  # métrica -> (tipo de modelo, rótulo)
    "comentarios_revisao": ("contagem", "Comentários de revisão"),
    "commits_apos_1a_revisao": ("contagem", "Commits após a 1ª revisão"),
    "horas_revisao_ativa": ("tempo", "Horas de revisão ativa"),
}
SECUNDARIAS = ["horas_ate_1a_revisao", "revisores_distintos"]
NOMES = {"ia_identificada": "Com IA", "sem_ia_identificada": "Sem IA identificada"}


# --------------------------------------------------------------------------- #
def definir_periodo(criado, modo):
    d = pd.Timestamp(criado)
    if modo == "trimestre":
        return f"{d.year}T{(d.month - 1) // 3 + 1}" if d >= pd.Timestamp("2025-01-01", tz="UTC") else "2025T1"
    if modo == "marcos":
        return periodo_de(d.to_pydatetime())
    if d < pd.Timestamp("2025-07-01", tz="UTC"):  # dez/2024 entra no 1º semestre de 2025
        return "2025S1"
    return f"{d.year}S{1 if d.month <= 6 else 2}"


def preparar(args):
    df = pd.read_csv(args.entrada)
    log = [f"PRs no arquivo: {len(df)}"]
    df = df[~df.repo.isin(args.excluir)]
    log.append(f"Após excluir {args.excluir}: {len(df)}")
    completos = df.groupby("par").grupo.transform("nunique") == 2
    df = df[completos]
    log.append(f"Após remover pares incompletos (PR inexistente na API): {len(df)}")
    df = df[df.desfecho != "aberto"]
    log.append(f"Após remover PRs ainda abertos: {len(df)}")
    df["periodo"] = df.criado.apply(lambda c: definir_periodo(c, args.periodo))
    df = df[df.periodo.notna() & (df.periodo != "transicao")]
    log.append(f"Após atribuir períodos ({args.periodo}): {len(df)}")
    df["ia"] = (df.grupo == "ia_identificada").astype(int)
    df["mesclado"] = (df.desfecho == "mesclado").astype(int)
    df["revisado"] = (~df.sem_revisao_externa.astype(bool)).astype(int)
    df["log_tamanho"] = np.log1p(df.linhas_alteradas)
    df["repo_id"] = df.repo.astype("category").cat.codes
    return df, log


# --------------------------------------------------------------------------- #
def cliff(a, b):
    a, b = np.asarray(a), np.asarray(b)
    if not len(a) or not len(b):
        return np.nan
    maior = (a[:, None] > b[None, :]).sum()
    menor = (a[:, None] < b[None, :]).sum()
    return (maior - menor) / (len(a) * len(b))


def magnitude(d):
    d = abs(d)
    if np.isnan(d):
        return ""
    return "desprezível" if d < 0.147 else "pequeno" if d < 0.33 else "médio" if d < 0.474 else "grande"


def testes_por_periodo(rev):
    linhas = []
    for metrica in list(ESFORCO) + SECUNDARIAS:
        for periodo, g in rev.groupby("periodo"):
            a = g.loc[g.ia == 1, metrica].dropna()
            b = g.loc[g.ia == 0, metrica].dropna()
            if len(a) < 3 or len(b) < 3:
                continue
            p = mannwhitneyu(a, b, alternative="two-sided").pvalue
            d = cliff(a, b)
            linhas.append({"metrica": metrica, "periodo": periodo, "n_ia": len(a), "n_sem_ia": len(b),
                           "mediana_ia": a.median(), "mediana_sem_ia": b.median(),
                           "p": p, "delta_cliff": round(d, 3), "efeito": magnitude(d)})
    t = pd.DataFrame(linhas)
    if len(t):
        principais = t.metrica.isin(ESFORCO)  # Holm só sobre as métricas principais
        t["p_holm"] = np.nan
        t.loc[principais, "p_holm"] = multipletests(t.loc[principais, "p"], method="holm")[1]
    return t


# --------------------------------------------------------------------------- #
def ajustar(formula, dados, familia=None):
    grupos = dados["repo_id"]
    if familia is None:
        modelo = smf.ols(formula, dados)
    else:
        modelo = smf.glm(formula, dados, family=familia)
    return modelo.fit(cov_type="cluster", cov_kwds={"groups": grupos})


def regressoes(df, rev, saida):
    controles = "log_tamanho + C(tipo) + C(repo)"
    modelos = []
    for metrica, (tipo, rotulo) in ESFORCO.items():
        d = rev.dropna(subset=[metrica]).copy()
        if tipo == "tempo":
            d["y"] = np.log1p(d[metrica])
            modelos.append((f"{rotulo} (OLS sobre log(1+horas))", "y ~ ia * C(periodo) + " + controles, d, None))
        else:
            d["y"] = d[metrica]
            modelos.append((f"{rotulo} (binomial negativa)", "y ~ ia * C(periodo) + " + controles, d,
                            sm.families.NegativeBinomial()))
    for y, rotulo in (("mesclado", "PR mesclado (logística)"), ("revisado", "PR com revisão externa (logística)")):
        modelos.append((rotulo, f"{y} ~ ia * C(periodo) + " + controles, df, sm.families.Binomial()))

    resumo = []
    with open(saida, "w") as f:
        f.write("Erros-padrão agrupados por repositório. Termos de interesse: 'ia' (diferença no período\n"
                "de referência) e 'ia:C(periodo)[...]' (quanto a diferença muda em cada período).\n"
                "O teste conjunto da interação responde à QP2/QP3: a diferença muda entre períodos?\n")
        for rotulo, formula, dados, familia in modelos:
            f.write("\n" + "=" * 78 + f"\n{rotulo}\n{formula}\n" + "=" * 78 + "\n")
            try:
                res = ajustar(formula, dados, familia)
                coefs = res.summary2().tables[1]
                interesse = coefs[coefs.index.str.startswith("ia")]
                f.write(interesse.to_string() + "\n")
                termos = res.wald_test_terms(scalar=True).table
                p_inter = termos.loc["ia:C(periodo)", "pvalue"] if "ia:C(periodo)" in termos.index else np.nan
                f.write(f"\nTeste conjunto da interação ia x período: p = {p_inter:.4f}\n")
                f.write(f"n = {int(res.nobs)}\n")
                resumo.append({"modelo": rotulo, "n": int(res.nobs),
                               "coef_ia_ref": round(coefs.loc["ia", "Coef."], 3),
                               "p_ia_ref": round(coefs.loc["ia", "P>|z|" if "P>|z|" in coefs else "P>|t|"], 4),
                               "p_interacao": round(p_inter, 4)})
            except Exception as e:
                f.write(f"Não foi possível ajustar: {e}\n")
                resumo.append({"modelo": rotulo, "n": len(dados), "erro": str(e)[:80]})
    return pd.DataFrame(resumo)


# --------------------------------------------------------------------------- #
def graficos(df, rev):
    periodos = sorted(df.periodo.unique())
    cores = {1: "#B5462A", 0: "#3D6A8C"}

    fig, eixos = plt.subplots(1, len(ESFORCO), figsize=(5 * len(ESFORCO), 4.2))
    for eixo, (metrica, (tipo, rotulo)) in zip(eixos, ESFORCO.items()):
        pos, dados, cor = [], [], []
        for i, p in enumerate(periodos):
            for j, ia in enumerate((1, 0)):
                v = rev[(rev.periodo == p) & (rev.ia == ia)][metrica].dropna()
                dados.append(np.log1p(v) if tipo == "tempo" else v)
                pos.append(i * 3 + j)
                cor.append(cores[ia])
        b = eixo.boxplot(dados, positions=pos, widths=0.8, patch_artist=True, showfliers=False)
        for caixa, c in zip(b["boxes"], cor):
            caixa.set_facecolor(c)
            caixa.set_alpha(0.75)
        eixo.set_xticks([i * 3 + 0.5 for i in range(len(periodos))], periodos)
        eixo.set_title(rotulo + (" — log(1+h)" if tipo == "tempo" else ""), fontsize=10)
        eixo.grid(axis="y", alpha=0.3)
    eixos[0].legend([plt.Rectangle((0, 0), 1, 1, color=cores[k]) for k in (1, 0)],
                    [NOMES["ia_identificada"], NOMES["sem_ia_identificada"]], fontsize=8)
    fig.suptitle("Esforço de revisão por período (PRs com revisão externa)")
    fig.tight_layout()
    fig.savefig(os.path.join(PASTA, "esforco_por_periodo.png"), dpi=150)
    plt.close(fig)

    fig, eixos = plt.subplots(1, 2, figsize=(10, 4))
    for eixo, (col, titulo) in zip(eixos, (("mesclado", "PRs mesclados (%)"),
                                           ("revisado", "PRs com revisão externa (%)"))):
        taxa = df.groupby(["periodo", "ia"])[col].mean().unstack() * 100
        for ia, desloc in ((1, -0.2), (0, 0.2)):
            eixo.bar(np.arange(len(taxa)) + desloc, taxa[ia], width=0.4, color=cores[ia],
                     label=NOMES["ia_identificada" if ia else "sem_ia_identificada"])
        eixo.set_xticks(range(len(taxa)), taxa.index)
        eixo.set_ylim(0, 100)
        eixo.set_title(titulo, fontsize=10)
        eixo.grid(axis="y", alpha=0.3)
    eixos[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(PASTA, "desfecho_por_periodo.png"), dpi=150)
    plt.close(fig)


# --------------------------------------------------------------------------- #
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--entrada", default="metricas_ampliada.csv")
    p.add_argument("--periodo", choices=["semestre", "trimestre", "marcos"], default="semestre")
    p.add_argument("--excluir", nargs="*", default=["pytorch/pytorch"],
                   help="repositórios a excluir (padrão: pytorch, que fecha PRs por bot em vez de mesclar)")
    p.add_argument("--piloto", action="store_true",
                   help="análise descritiva das PRs do piloto (30 dias)")
    args = p.parse_args()

    os.makedirs(PASTA, exist_ok=True)
    pd.set_option("display.width", 140)

    if args.piloto:
        from analise_piloto import executar
        executar(args.entrada, PASTA)
        return

    df, log = preparar(args)

    rev = df[df.revisado == 1]
    print("\n".join(log))

    print("\n=== A) Todos os PRs finalizados: desfecho e revisão externa (%) ===")
    a = (df.groupby(["periodo", "grupo"])
           .agg(n=("ia", "size"), mesclados=("mesclado", "mean"), com_revisao=("revisado", "mean")))
    a[["mesclados", "com_revisao"]] = (a[["mesclados", "com_revisao"]] * 100).round(1)
    print(a.to_string())
    a.to_csv(os.path.join(PASTA, "desfecho_por_periodo.csv"))

    print("\n=== B) PRs com revisão externa: medianas [Q1-Q3] ===")
    desc = []
    for (periodo, grupo), g in rev.groupby(["periodo", "grupo"]):
        linha = {"periodo": periodo, "grupo": NOMES[grupo], "n": len(g)}
        for m in list(ESFORCO) + SECUNDARIAS:
            q = g[m].quantile([0.25, 0.5, 0.75])
            linha[m] = f"{q[0.5]:.1f} [{q[0.25]:.1f}-{q[0.75]:.1f}]"
        desc.append(linha)
    desc = pd.DataFrame(desc)
    print(desc.to_string(index=False))
    desc.to_csv(os.path.join(PASTA, "descritivo_esforco.csv"), index=False)

    print("\n=== QP1) Mann-Whitney por período (IA x sem IA), delta de Cliff ===")
    t = testes_por_periodo(rev)
    t.to_csv(os.path.join(PASTA, "testes_por_periodo.csv"), index=False)
    if len(t):
        print(t.round(4).to_string(index=False))

    print("\n=== QP2/QP3) Regressões com interação IA x período ===")
    r = regressoes(df, rev, os.path.join(PASTA, "regressoes.txt"))
    print(r.to_string(index=False))
    r.to_csv(os.path.join(PASTA, "regressoes_resumo.csv"), index=False)

    graficos(df, rev)
    print(f"\nTabelas, regressoes.txt e gráficos em {PASTA}/")


if __name__ == "__main__":
    main()