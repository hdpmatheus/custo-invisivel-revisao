"""Configurações do estudo. Tudo o que é decisão metodológica fica aqui,
para que o protocolo e o código digam a mesma coisa."""
import re
from datetime import date

DB_PATH = "dados.sqlite"

# ---------------------------------------------------------------------------
# 3.4 Períodos: marcos fixados ANTES da coleta. Confirmem as datas e as fontes.
# PRs criados antes do primeiro marco ficam sem período (excluídos).
# ---------------------------------------------------------------------------
PERIODOS = [
    ("P1", date(2023, 3, 14)),  # GPT-4                         [confirmar fonte]
    ("P2", date(2024, 3, 12)),  # Devin anunciado               [confirmar fonte]
    ("P3", date(2025, 5, 19)),  # agentes integrados ao GitHub  [confirmar fonte]
    # ("P4", date(2026, M, D)), # A DEFINIR no protocolo
]
DIAS_TRANSICAO = 30  # janela excluída após cada marco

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
    "dependabot", "renovate", "github-actions", "pre-commit-ci", "coderabbitai",
    "codecov", "netlify", "vercel", "sonarcloud", "copilot-pull-request-reviewer",
}

# Tipo de mudança, pelo título (controle). A ordem importa: a primeira que casar vence.
TIPOS = [
    ("documentacao", re.compile(r"\b(docs?|documentation|readme|typo)\b", re.I)),
    ("teste", re.compile(r"\b(tests?|testing|coverage)\b", re.I)),
    ("correcao", re.compile(r"\b(fix(es|ed)?|bug|hotfix|patch)\b", re.I)),
]