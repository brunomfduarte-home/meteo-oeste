"""Nome da tempestade, quando nomeada: só vale se um comunicado do IPMA em vigor para o continente o disser.

Mesma regra do assistente do SMPC no Telegram, para os relatórios e as mensagens dizerem sempre o mesmo.
"""
import html
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

URL = "https://www.ipma.pt/pt/otempo/comunicados/"
LISBON = ZoneInfo("Europe/Lisbon")
H = timedelta(hours=1)
KEEP = 12 * H  # sem resposta do IPMA, vale o último nome lido, até 12 h
# lista do grupo sudoeste (IPMA, AEMET, Météo-France…) para 2026/27; os outros nomes só valem fora de texto em maiúsculas
LISTA = re.compile(r"(Adam|Bruna|Charles|Diane|Eric|Flora|Gabriel|H[eé]lo[iï]se|Igor|Julia|Kevin|Lola|Michel|Nathalie"
                   r"|Oscar|Paola|Rafael|Sandra|Thomas|Vera|Walter)", re.I)
NAO_SAO = re.compile(r"(Atl[âa]ntic[ao]|Tropical|Subtropical|Extratropical|P[óo]s|Frontal|T[ée]rmica|Ib[ée]rica|Isl[âa]ndia"
                     r"|Centrada|Cavada|Complexa|A[çc]ores|Madeira|Portugal|Norte|Sul|Este|Oeste|Mediterr[âa]n\S*|Nota"
                     r"|Assunto|Data|Comunicado|IPMA|Instituto|Avisos?|Previs[ãa]o)", re.I)
NOME = re.compile(
    r"(?<![^\W\d_])(depress[ãa]o|tempestade|ciclone|furac[ãa]o)"
    r"(?:[\s,(]+(?:p[óo]s-tropical|extratropical|subtropical|tropical|atl[âa]ntica|cavada|complexa|centrada"
    r"|denominad[ao]|designad[ao]|nomead[ao]|chamad[ao]|com o nome(?: de)?|de nome))*"
    r"[\s,(\"'«“‘]+([^\W\d_](?:[^\W\d_]|-){2,})", re.I)


def _texto(pagina):
    s = re.sub(r"<(script|style)[\s\S]*?</\1>", " ", pagina, flags=re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s))


def ler(pagina, now):
    """{nome, tipo, ate} do primeiro comunicado em vigor para o continente que nomeie a tempestade, ou None."""
    partes = re.split(r"Comunicado v[áa]lido entre", _texto(pagina), flags=re.I)[1:]
    if not partes and not re.search("comunicado", pagina, re.I):
        raise ValueError("Página de comunicados do IPMA inesperada")
    for p in partes:
        datas = [datetime.strptime(" ".join(m), "%Y-%m-%d %H:%M").replace(tzinfo=LISBON)
                 for m in re.findall(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d)", p[:200])][:2]
        corpo = re.split(r"Data de edi[çc][ãa]o", p, flags=re.I)[0]
        m = re.search(r"Assunto:(.{0,160})", corpo, re.I)
        assunto = m.group(1) if m else ""
        if len(datas) < 2 or datas[1] <= now or datas[0] > now + H:
            continue
        if re.search(r"madeira|a[çc]ores", assunto, re.I) and not re.search("continente", assunto, re.I):
            continue
        for tipo, nome in NOME.findall(corpo):
            if not nome[0].isupper():
                continue
            if LISTA.fullmatch(nome) or (nome[1:] == nome[1:].lower() and not NAO_SAO.fullmatch(nome)):
                return {"nome": nome[0] + nome[1:].lower(), "tipo": tipo.lower(), "ate": datas[1].isoformat()}
    return None


def collect(now, previous=None):
    """(tempestade ou None, erro ou None). Se o IPMA não responder, mantém o último nome lido há menos de 12 h."""
    try:
        with urlopen(Request(URL, headers={"User-Agent": "SMPC-Obidos-meteo/1.0"}), timeout=15) as r:
            found = ler(r.read().decode("utf-8", "replace"), now)
        return ({**found, "em": now.isoformat()} if found else None), None
    except Exception as error:  # noqa: BLE001 - o nome é informação extra: nunca pode parar a análise
        keep = previous if atual(previous, now) and now - datetime.fromisoformat(previous["em"]) < KEEP else None
        return keep, str(error)


def atual(t, now):
    """A tempestade guardada, se o comunicado que a nomeia ainda estiver em vigor."""
    return t if t and t.get("nome") and datetime.fromisoformat(t["ate"]) > now else None


def frase(t):
    artigo = "ao" if re.match("ciclone|furac", t["tipo"]) else "à"
    return f"Devido {artigo} {t['tipo']} {t['nome']}, segundo o IPMA"
