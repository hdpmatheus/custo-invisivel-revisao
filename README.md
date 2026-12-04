# O custo invisível da revisão — pipeline de mineração

Cada script corresponde a uma etapa da metodologia (Figura 1 da Seção 3).

| Arquivo | Etapa | O que faz |
|---|---|---|
| `config.py` | 3.3, 3.4 | Períodos, marcas de agentes, termos textuais, bots. **Decisões ficam aqui.** |
| `coleta.py` | 3.5 | Baixa os PRs via GraphQL e guarda o JSON bruto em `dados.sqlite` |
| `rotulagem.py` | 3.3 | Classifica cada PR: `ia_agente`, `ia_textual_candidato`, `sem_ia`, `excluido_bot` |
| `metricas.py` | 3.6 | Calcula as métricas e gera `metricas.csv` |
| `amostra.py` | 3.5, 3.8 | Fichas do piloto e pareamento IA × sem IA |
| `kappa.py` | 3.3 | Concordância entre avaliadores e lista de divergências |
| `teste_offline.py` | — | Confere a lógica com PRs simulados (não usa internet) |

## Instalação

```bash
pip install requests pandas
python teste_offline.py          # deve mostrar 18/18
```

Crie um token em GitHub → Settings → Developer settings → Personal access tokens →
**Fine-grained**, só com acesso de leitura a repositórios públicos. Nunca coloque o token no
código nem no Git.

```bash
export GITHUB_TOKEN=github_pat_...      # Windows (cmd): set GITHUB_TOKEN=github_pat_...
```

## Piloto (Seção 3.8)

```bash
# 1. Coletar 2 ou 3 repositórios num período curto (alguns minutos cada)
python coleta.py dono/repo1 --inicio 2025-06 --fim 2025-09
python coleta.py dono/repo2 --inicio 2023-06 --fim 2023-09

# 2. Rotular e calcular métricas
python metricas.py

# 3. Gerar as fichas (ex.: 4 colegas, 10 PRs cada; cada PR vai para 2 colegas)
python amostra.py ficha --avaliadores 4 --por-avaliador 10

# 4. Vocês preenchem 'rotulo' em gabarito_grupo.csv SEM olhar a coluna 'grupo' antes.
#    Os colegas preenchem as fichas seguindo guia_rotulagem.md.

# 5. Concordância e divergências
python kappa.py gabarito_grupo.csv ficha_avaliador_*.csv
```

## Estudo completo

```bash
python coleta.py dono/repo --inicio 2023-01 --fim 2026-08    # para cada repositório
python metricas.py
python amostra.py parear                                      # gera amostra_pareada.csv
```

## Limitações conhecidas do código (registrar no artigo)

- Listas com mais de 100 commits, revisões ou comentários são cortadas; a coluna `truncado` marca esses PRs.
- "Commits após a 1ª revisão" usa a data do commit, que pode ser anterior ao push em casos de rebase.
- Em PRs abertos por conta de agente, quem acionou o agente é aproximado pelas pessoas atribuídas ao PR.
- A busca do GitHub devolve no máximo 1000 PRs por mês por repositório; o script avisa quando isso acontece.
- PRs `ia_textual_candidato` precisam de confirmação manual antes da análise final.

## Apresentação: AIDev + grupo de comparação (etapas 2 a 5 do plano)

| Arquivo | O que faz |
|---|---|
| `aidev_amostra.py` | Baixa só as tabelas pequenas do AIDev-pop, mostra período e agentes, lista repositórios Python/TS candidatos e tira uma amostra de PRs com IA (`amostra_ia.csv`) |
| `grupo_comparacao.py` | Para os repositórios escolhidos, pareia cada PR do AIDev com um PR do mesmo repositório e mês, fora do AIDev, sem bot e sem marcas de IA (`amostra_dois_grupos.csv`); PRs com marcas de IA vão para `casos_duvidosos.csv` |

```bash
pip install -r requirements.txt
python aidev_amostra.py                                  # explorar e escolher repositórios
python grupo_comparacao.py dono/repo1 dono/repo2 --n 5   # precisa do GITHUB_TOKEN
```
