"""Teste sem internet: cria PRs simulados e confere rotulagem e métricas.
    python teste_offline.py
"""
from metricas import calcular, dt, periodo_de


def pr(**kw):
    base = {
        "number": 1, "title": "Add feature", "body": "", "url": "https://github.com/x/y/pull/1",
        "state": "MERGED", "isDraft": False,
        "createdAt": "2025-08-01T10:00:00Z", "closedAt": "2025-08-03T10:00:00Z",
        "mergedAt": "2025-08-03T10:00:00Z", "additions": 120, "deletions": 30, "changedFiles": 4,
        "headRefName": "feature-x", "authorAssociation": "CONTRIBUTOR",
        "author": {"login": "alice", "__typename": "User"}, "mergedBy": {"login": "bob"},
        "assignees": {"nodes": []}, "labels": {"nodes": []},
        "commits": {"totalCount": 1, "nodes": [
            {"commit": {"committedDate": "2025-08-01T09:00:00Z", "message": "Add feature"}}]},
        "reviews": {"totalCount": 0, "nodes": []},
        "comments": {"totalCount": 0, "nodes": []},
        "timelineItems": {"nodes": []},
    }
    base.update(kw)
    return base


def rev(login, state, quando, body="", n=0, tipo="User"):
    return {
        "author": {"login": login, "__typename": tipo},
        "state": state,
        "submittedAt": quando,
        "body": body,
        "comments": {
            "totalCount": n,
            "nodes": [
                {"createdAt": quando} for _ in range(n)
            ],
        },
    }


def checar(nome, obtido, esperado):
    ok = obtido == esperado
    print(f"{'OK  ' if ok else 'FALHOU'} {nome}: {obtido!r}" + ("" if ok else f" (esperado {esperado!r})"))
    return ok


resultados = []

# 1. PR do Copilot agent, aberto como rascunho, revisado por humano e por bot
m = calcular("x/y", pr(
    author={"login": "Copilot", "__typename": "Bot"}, headRefName="copilot/fix-123",
    assignees={"nodes": [{"login": "alice"}]},
    timelineItems={"nodes": [{"createdAt": "2025-08-01T12:00:00Z"}]},
    reviews={"totalCount": 3, "nodes": [
        rev("coderabbitai", "COMMENTED", "2025-08-01T12:05:00Z", "bot review", 5, "Bot"),
        rev("alice", "COMMENTED", "2025-08-01T13:00:00Z", "eu acionei", 1),
        rev("bob", "CHANGES_REQUESTED", "2025-08-01T14:00:00Z", "ajustar", 3),
    ]},
    commits={"totalCount": 2, "nodes": [
        {"commit": {"committedDate": "2025-08-01T11:00:00Z", "message": "Initial plan"}},
        {"commit": {"committedDate": "2025-08-02T09:00:00Z", "message": "Address review"}}]},
))
resultados += [
    checar("copilot: grupo", m["grupo"], "ia_agente"),
    checar("copilot: agente", m["agente"], "copilot"),
    checar("copilot: alice (acionou) e bob contam; bot sai", m["revisores_distintos"], 2),
    checar("copilot: comentários = (1+1) alice + (3+1) bob", m["comentarios_revisao"], 6),
    checar("copilot: commits após 1a revisão", m["commits_apos_1a_revisao"], 1),
    checar("copilot: relógio começa no ready_for_review", m["horas_ate_1a_revisao"], 1.0),
    checar("copilot: revisão ativa até o merge", m["horas_revisao_ativa"], 45.0),
    checar("copilot: fora do recorte", m["periodo"], None),
]

# 2. PR do Claude Code identificado pelo trailer do commit
m = calcular("x/y", pr(commits={"totalCount": 1, "nodes": [{"commit": {
    "committedDate": "2025-08-01T09:00:00Z",
    "message": "Fix bug\n\nCo-Authored-By: Claude <noreply@anthropic.com>"}}]}))
resultados += [checar("claude code via trailer", (m["grupo"], m["agente"]), ("ia_agente", "claude_code"))]

# 3. Menção textual em 2023 vira candidato; tipo pelo título
m = calcular("x/y", pr(title="Fix parser", body="I wrote this with ChatGPT's help",
                       createdAt="2023-06-01T10:00:00Z", mergedAt=None,
                       closedAt="2023-06-02T10:00:00Z"))
resultados += [
    checar("textual: grupo", m["grupo"], "ia_textual_candidato"),
    checar("textual: fora do recorte", m["periodo"], None),
    checar("textual: desfecho", m["desfecho"], "fechado_sem_merge"),
    checar("textual: tipo", m["tipo"], "correcao"),
]

# 4. Dependabot é excluído
m = calcular("x/y", pr(author={"login": "dependabot", "__typename": "Bot"},
                       headRefName="dependabot/pip/requests-2.32"))
resultados += [checar("dependabot excluído", m["grupo"], "excluido_bot")]


# 5. PR humano sem revisão e na transição do piloto
m = calcular("x/y", pr(
    createdAt="2025-09-29T10:00:00Z",
    closedAt="2025-10-03T10:00:00Z",
    mergedAt="2025-10-03T10:00:00Z",
))
resultados += [
    checar("humano: grupo", m["grupo"], "sem_ia"),
    checar("humano: sem revisão externa",
           m["sem_revisao_externa"], True),
    checar("humano: transição", m["periodo"], "transicao"),
]

# 6. PR fora do recorte
m = calcular("x/y", pr(createdAt="2023-01-10T10:00:00Z"))
resultados += [
    checar("fora do recorte", m["periodo"], None)
]

# 7. Testes dos limites das janelas
for descricao, instante, esperado in [
    ("antes: início", "2025-08-28T00:00:00Z", "antes"),
    ("antes: final", "2025-09-24T23:59:59Z", "antes"),
    ("transição: início", "2025-09-25T00:00:00Z", "transicao"),
    ("marco", "2025-09-29T12:00:00Z", "transicao"),
    ("transição: final", "2025-10-05T23:59:59Z", "transicao"),
    ("depois: início", "2025-10-06T00:00:00Z", "depois"),
    ("depois: final", "2025-11-02T23:59:59Z", "depois"),
    ("fora: dia seguinte", "2025-11-03T00:00:00Z", None),
]:
    resultados.append(
        checar(descricao, periodo_de(dt(instante)), esperado)
    )


# 8. Revisões humanas e comentários de código
m = calcular("x/y", pr(reviews={
    "totalCount": 3,
    "nodes": [
        rev(
            "bob", "COMMENTED",
            "2025-08-01T13:00:00Z", "ajustar", 3
        ),
        rev(
            "bob", "APPROVED",
            "2025-08-02T13:00:00Z", "", 0
        ),
        rev(
            "cubic-dev-ai", "COMMENTED",
            "2025-08-02T15:00:00Z", "bot", 4, "User"
        ),
    ],
}))

resultados += [
    checar("piloto: revisões humanas",
           m["revisoes_humanas"], 2),
    checar("piloto: comentários no código",
           m["comentarios_codigo_humanos"], 3),
    checar("piloto: mensagens gerais",
           m["mensagens_revisao_humanas"], 1),
    checar("piloto: recebeu revisão",
           m["com_revisao_humana"], True),
]

# 9. PR sem nenhuma revisão humana
m = calcular("x/y", pr())

resultados += [
    checar("piloto: zero revisões",
           m["revisoes_humanas"], 0),
    checar("piloto: zero comentários",
           m["comentarios_codigo_humanos"], 0),
    checar("piloto: não recebeu revisão",
           m["com_revisao_humana"], False),
]

# 10. Lista de revisões incompleta
m = calcular("x/y", pr(reviews={
    "totalCount": 101,
    "nodes": [],
}))

resultados += [
    checar("piloto: lista incompleta",
           m["revisoes_incompletas"], True),
    checar("piloto: contagem ausente",
           m["revisoes_humanas"], None),
    checar("piloto: presença desconhecida",
           m["com_revisao_humana"], None),
]

# 11. Revisor sem login verificável
m = calcular("x/y", pr(reviews={
    "totalCount": 1,
    "nodes": [{
        "author": {
            "login": None,
            "__typename": "User",
        },
        "state": "COMMENTED",
        "submittedAt": "2025-08-02T15:00:00Z",
        "body": "texto",
        "comments": {"totalCount": 2},
    }],
}))

resultados += [
    checar("piloto: autor sem login",
           m["revisoes_humanas"], 0),
]

# 12. Revisão depois dos primeiros 30 dias.
m = calcular("x/y", pr(reviews={"totalCount": 2, "nodes": [
    rev("bob", "COMMENTED", "2025-08-30T10:00:00Z", "dentro", 1),
    rev("bob", "APPROVED", "2025-08-31T10:00:00Z", "fora", 1),
]}))

resultados += [
    checar("piloto: revisão dentro de 30 dias",
           m["revisoes_humanas"], 1),
    checar("piloto: comentário dentro de 30 dias",
           m["comentarios_codigo_humanos"], 1),
    checar("piloto: mensagem dentro de 30 dias",
           m["mensagens_revisao_humanas"], 1),
]

# 13. Comentário tardio em uma revisão dentro da janela.
comentario_tardio = rev(
    "bob", "COMMENTED", "2025-08-03T10:00:00Z", "ok", 2
)

comentario_tardio["comments"]["nodes"][1]["createdAt"] = (
    "2025-09-03T10:00:00Z"
)

m = calcular("x/y", pr(reviews={
    "totalCount": 1,
    "nodes": [comentario_tardio],
}))

resultados += [
    checar("piloto: revisões com comentário tardio",
           m["revisoes_humanas"], 1),
    checar("piloto: somente comentário no prazo",
           m["comentarios_codigo_humanos"], 1),
]

# 14. Comentários incompletos.
comentarios_truncados = rev(
    "bob", "COMMENTED", "2025-08-02T10:00:00Z", "", 2
)

comentarios_truncados["comments"]["nodes"] = (
    comentarios_truncados["comments"]["nodes"][:1]
)

m = calcular("x/y", pr(reviews={
    "totalCount": 1,
    "nodes": [comentarios_truncados],
}))

resultados += [
    checar("piloto: comentário truncado",
           m["comentarios_incompletos"], True),
    checar("piloto: comentário truncado ausente",
           m["comentarios_codigo_humanos"], None),
    checar("piloto: revisões ainda contadas",
           m["revisoes_humanas"], 1),
]

assert all(resultados), "Uma ou mais verificações falharam"

print(f"\n{sum(resultados)}/{len(resultados)} verificações passaram")
