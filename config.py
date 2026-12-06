"""Configurações do estudo. Tudo o que é decisão metodológica fica aqui,
para que o protocolo e o código digam a mesma coisa."""
import re
from datetime import date

DB_PATH = "dados.sqlite"


# ---------------------------------------------------------------------------
# 3.4 Recorte temporal do artigo piloto
# Datas em UTC. O início é incluído e o fim é exclusivo.
#
# Marco: lançamento do Claude Sonnet 4.5 em 29/09/2025.
# O marco é uma referência temporal, não uma atribuição causal.
# ---------------------------------------------------------------------------

MARCO_NOME = "Claude Sonnet 4.5"
MARCO_DATA = date(2025, 9, 29)
# Cada PR será observada durante 30 dias após sua criação (UTC).
DIAS_OBSERVACAO = 30

JANELAS = {
    "antes": (
        date(2025, 8, 28),
        date(2025, 9, 25),
    ),
    "transicao": (
        date(2025, 9, 25),
        date(2025, 10, 6),
    ),
    "depois": (
        date(2025, 10, 6),
        date(2025, 11, 3),
    ),
}


# ---------------------------------------------------------------------------
# 3.3 Fase B: marcas de agentes. Conferir no piloto e contra as regras do AIDev.
# ---------------------------------------------------------------------------
AGENTES_LOGIN = {            # login do autor do PR (minúsculas)
    "copilot": "copilot",
    "copilot-swe-agent": "copilot",
    "devin-ai-integration": "devin",
    "google-labs-jules": "jules",
}
AGENTES_BRANCH = {           # prefixo do nome da branch
    "codex/": "codex",
    "copilot/": "copilot",
    "devin/": "devin",
    "cursor/": "cursor",
    "claude/": "claude_code",
}
AGENTES_TEXTO = [            # assinaturas no corpo do PR ou nos commits
    (re.compile(r"generated with \[?claude code", re.I), "claude_code"),
    (re.compile(r"co-authored-by:\s*claude\b", re.I), "claude_code"),
    (re.compile(r"co-authored-by:\s*copilot\b", re.I), "copilot"),
    (re.compile(r"co-authored-by:\s*cursor", re.I), "cursor"),
]

# ---------------------------------------------------------------------------
# 3.3 Fase A: declaração textual. Gera CANDIDATOS: todos exigem confirmação manual.
# ---------------------------------------------------------------------------
TERMOS_TEXTUAIS = re.compile(
    r"\b(ai[- ]generated|"
    r"generated (by|with|using) (an? )?(ai|llm|chatgpt|claude|copilot|gemini|cursor)|"
    r"(written|wrote|created|made|drafted)( this| it)? (with|using) (the help of )?(ai|an llm|chatgpt|claude|copilot|gemini|cursor))\b",
    re.I,
)

# Bots de manutenção: PRs abertos por eles são excluídos, e seus comentários
# não contam como revisão. Qualquer conta do tipo Bot também é tratada como bot.

BOTS_EXTRAS = {
    "dependabot", "renovate", "github-actions",
    "pre-commit-ci", "coderabbitai",
    "codecov", "netlify", "vercel", "sonarcloud",
    "copilot-pull-request-reviewer",
    "cubic-dev-ai",
    "qodo-code-review",
    "qodo-merge",
    "qodo-ai",
    "pr-agent-pro",
}


# Tipo de mudança, pelo título (controle). A ordem importa: a primeira que casar vence.
TIPOS = [
    ("documentacao", re.compile(r"\b(docs?|documentation|readme|typo)\b", re.I)),
    ("teste", re.compile(r"\b(tests?|testing|coverage)\b", re.I)),
    ("correcao", re.compile(r"\b(fix(es|ed)?|bug|hotfix|patch)\b", re.I)),
]