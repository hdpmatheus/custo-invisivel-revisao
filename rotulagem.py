"""Etapa 2 (identificação): classifica cada PR em um de quatro grupos.

    ia_agente            marca estruturada de agente (Fase B)
    ia_textual_candidato menção textual a IA (Fase A): EXIGE confirmação manual
    sem_ia               nenhuma marca encontrada
    excluido_bot         aberto por bot de manutenção (dependabot etc.)

A evidência que disparou a regra é devolvida junto, para facilitar a validação.
"""
from config import AGENTES_BRANCH, AGENTES_LOGIN, AGENTES_TEXTO, BOTS_EXTRAS, TERMOS_TEXTUAIS


def login_de(ator):
    if not ator:
        return ""
    return ator["login"].lower().removesuffix("[bot]")


def eh_bot(ator):
    """Conta automatizada: tipo Bot na API, sufixo [bot] ou lista de bots conhecidos."""
    if not ator:
        return True  # conta apagada ("ghost"): tratamos como não humana
    return (ator.get("__typename") == "Bot" or ator["login"].lower().endswith("[bot]")
            or login_de(ator) in BOTS_EXTRAS)


def rotular(pr):
    autor = login_de(pr.get("author"))
    branch = (pr.get("headRefName") or "").lower()
    corpo = pr.get("body") or ""
    mensagens = "\n".join(n["commit"]["message"] for n in pr["commits"]["nodes"])
    rotulos = " ".join(n["name"] for n in pr["labels"]["nodes"])

    # Fase B: marcas de agentes
    if autor in AGENTES_LOGIN:
        return "ia_agente", AGENTES_LOGIN[autor], f"autor={autor}"
    for prefixo, agente in AGENTES_BRANCH.items():
        if branch.startswith(prefixo):
            return "ia_agente", agente, f"branch={branch}"
    for padrao, agente in AGENTES_TEXTO:
        if m := padrao.search(corpo + "\n" + mensagens):
            return "ia_agente", agente, f"texto='{m.group(0)}'"

    # Bots de manutenção ficam fora do estudo
    if eh_bot(pr.get("author")):
        return "excluido_bot", "", f"autor={autor}"

    # Fase A: menção textual (candidato a confirmar)
    texto = "\n".join([pr.get("title") or "", corpo, mensagens, rotulos])
    if m := TERMOS_TEXTUAIS.search(texto):
        trecho = texto[max(0, m.start() - 40): m.end() + 40].replace("\n", " ")
        return "ia_textual_candidato", "", f"...{trecho}..."

    return "sem_ia", "", ""
