"""Concordância entre avaliadores (kappa de Cohen), pela coluna 'rotulo'.

    python kappa.py gabarito_grupo.csv ficha_avaliador_1.csv ficha_avaliador_2.csv ...

Compara o gabarito do grupo com cada ficha (nos PRs em comum) e mostra as
divergências, que são o material para ajustar o guia de rotulagem.
Também compara a heurística (coluna 'grupo' do gabarito) com o rótulo do grupo.
"""
import sys

import pandas as pd


def kappa(a, b):
    n = len(a)
    if n == 0:
        return float("nan")
    po = sum(x == y for x, y in zip(a, b)) / n
    cats = set(a) | set(b)
    pe = sum((list(a).count(c) / n) * (list(b).count(c) / n) for c in cats)
    return 1.0 if pe == 1 else (po - pe) / (1 - pe)


def normalizar(s):
    return s.fillna("").astype(str).str.strip().str.lower()


def main():
    gab = pd.read_csv(sys.argv[1])
    gab["rotulo"] = normalizar(gab["rotulo"])

    # heurística x rótulo manual do grupo
    h = gab[gab.rotulo != ""]
    if len(h):
        heur = h.grupo.map(lambda g: "ia" if g.startswith("ia_") else "sem_ia")
        print(f"Heurística x grupo: kappa = {kappa(heur, h.rotulo):.2f} (n={len(h)})")

    for caminho in sys.argv[2:]:
        f = pd.read_csv(caminho)
        f["rotulo"] = normalizar(f["rotulo"])
        m = gab.merge(f[["id", "rotulo", "observacao"]], on="id", suffixes=("_grupo", "_aval"))
        m = m[(m.rotulo_grupo != "") & (m.rotulo_aval != "")]
        print(f"\n{caminho}: kappa = {kappa(m.rotulo_grupo, m.rotulo_aval):.2f} (n={len(m)})")
        for _, r in m[m.rotulo_grupo != m.rotulo_aval].iterrows():
            print(f"  {r.id}: grupo={r.rotulo_grupo} avaliador={r.rotulo_aval} {r.url}"
                  + (f"  obs: {r.observacao}" if isinstance(r.observacao, str) else ""))


if __name__ == "__main__":
    main()
