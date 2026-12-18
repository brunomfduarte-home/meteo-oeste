"""Classes e interpretação operacional dos índices pirometeorológicos.

FWI: classes do IPMA. Componentes (FFMC, DMC, DC, ISI, BUI): classes de interpretação do sistema
canadiano (referência usada em Portugal para leitura operacional). RCM/PIR: classes oficiais do IPMA.
"""
CLASS_NAMES = ["Reduzido", "Moderado", "Elevado", "Muito elevado", "Máximo", "Extremo", "Excecional"]
CLASS_COLORS = ["#2e9e4f", "#f6d21b", "#f07f13", "#d7263d", "#7b1e3a", "#4a0e2e", "#1a1a1a"]
TEXT_ON = ["#fff", "#1f1f1f", "#1f1f1f", "#fff", "#fff", "#fff", "#fff"]

# FWI (IPMA): limites inferiores das classes Moderado … Excecional
FWI_LIMITS = [8.2, 17.2, 24.6, 38.3, 50.1, 64.0]

RCM_NAMES = {1: "Reduzido", 2: "Moderado", 3: "Elevado", 4: "Muito elevado", 5: "Máximo"}
RCM_COLORS = {1: "#2e9e4f", 2: "#f6d21b", 3: "#f07f13", 4: "#d7263d", 5: "#7b1e3a"}

# Componentes: limites (Moderado, Elevado, Muito elevado, Extremo) e leitura prática
COMPONENTS = {
    "ffmc": {
        "nome": "FFMC · combustíveis finos mortos", "limites": [74, 84, 88, 91],
        "traduz": "Humidade da folhada, erva seca e agulhas (2 cm superficiais). Reage em horas a 2–3 dias.",
        "efeitos": [
            "Ignição difícil; faúlhas raramente pegam.",
            "Ignição possível com chama direta; focos secundários pouco prováveis.",
            "Ignição fácil por faíscas e beatas; primeiros focos secundários.",
            "Ignição muito fácil; projeções criam focos secundários com frequência.",
            "Quase todas as faúlhas originam ignição; focos secundários muito prováveis a distância.",
        ],
    },
    "dmc": {
        "nome": "DMC · manta morta (5–10 cm)", "limites": [13, 28, 43, 64],
        "traduz": "Secura da camada de folhada compactada. Reage em semanas; indica consumo de combustível.",
        "efeitos": [
            "Manta morta húmida: o fogo consome só a superfície.",
            "Consumo moderado; o fogo começa a entrar na manta morta.",
            "Combustão em profundidade; maior libertação de energia e fumo.",
            "Manta morta disponível: combustão persistente, difícil de extinguir sem revolvimento.",
            "Consumo quase total da manta morta; combustão lenta e prolongada.",
        ],
    },
    "dc": {
        "nome": "DC · seca profunda (10–20 cm)", "limites": [80, 190, 300, 425],
        "traduz": "Seca acumulada em combustíveis grossos, troncos e solo orgânico. Reage em meses.",
        "efeitos": [
            "Combustíveis grossos húmidos: rescaldo simples.",
            "Algum consumo de combustível grosso; rescaldo normal.",
            "Troncos e raízes ardem; rescaldo exigente e vigilância pós-incêndio necessária.",
            "Rescaldo difícil e demorado; reacendimentos prováveis a partir de troncos e cepos.",
            "Seca extrema: fogo subterrâneo, reacendimentos frequentes dias depois; rescaldo com máquinas e água.",
        ],
    },
    "isi": {
        "nome": "ISI · propagação inicial", "limites": [2, 5, 10, 15],
        "traduz": "Velocidade de propagação esperada logo após a ignição (FFMC + vento).",
        "efeitos": [
            "Propagação lenta; ataque inicial fácil.",
            "Propagação moderada; ataque inicial eficaz se rápido.",
            "Propagação rápida; ataque inicial tem de ser imediato e com meios reforçados.",
            "Propagação muito rápida; risco de fuga ao ataque inicial.",
            "Propagação extrema; frentes rápidas, projeções a longa distância.",
        ],
    },
    "bui": {
        "nome": "BUI · combustível disponível", "limites": [20, 40, 60, 90],
        "traduz": "Quantidade total de combustível disponível para arder (DMC + DC).",
        "efeitos": [
            "Pouco combustível disponível; fogos de baixa intensidade.",
            "Combustível disponível moderado.",
            "Muito combustível disponível; intensidade e tempo de residência elevados.",
            "Combustível disponível muito elevado; fogos intensos e persistentes.",
            "Disponibilidade extrema; grande intensidade e combustão prolongada.",
        ],
    },
    "fwi": {
        "nome": "FWI · intensidade da frente", "limites": FWI_LIMITS,
        "traduz": "Energia libertada pela frente de chamas (ISI + BUI). Base do RCM/PIR do IPMA.",
        "efeitos": [
            "Fogo de superfície, de baixa intensidade; controlo com meios terrestres.",
            "Intensidade moderada; controlo possível com ataque inicial adequado.",
            "Fogo de alta intensidade com passagem a copas; meios aéreos e máquinas necessários.",
            "Fogo muito intenso, copas ativas; combate direto à cabeça perigoso.",
            "Intensidade extrema, copas ativas e focos secundários muito prováveis.",
            "Intensidade excecional; controlo extremamente difícil, prioridade à proteção de pessoas.",
            "Comportamento excecional; apenas ações de proteção e evacuação.",
        ],
    },
}

HAINES = [(3, "Baixo", "Atmosfera estável; colunas de fumo pouco desenvolvidas."),
          (4, "Moderado", "Alguma instabilidade; colunas de convecção possíveis."),
          (5, "Elevado", "Atmosfera instável e seca em altitude: crescimento rápido do incêndio."),
          (6, "Muito elevado", "Instabilidade forte: colunas convectivas, comportamento errático e projeções.")]


def klass(value, limits):
    """Índice da classe (0 = Reduzido/Baixo)."""
    if value is None:
        return None
    return sum(value >= x for x in limits)


def fwi_class(value):
    return klass(value, FWI_LIMITS)


def component(key, value):
    c = COMPONENTS[key]
    k = klass(value, c["limites"])
    if k is None:
        return None
    names = CLASS_NAMES if key == "fwi" else ["Baixo", "Moderado", "Elevado", "Muito elevado", "Extremo"]
    return {"classe": k, "nome": names[k], "cor": CLASS_COLORS[k], "efeito": c["efeitos"][k]}


def haines(t850, t700, td850):
    """Índice de Haines de nível médio (850–700 hPa)."""
    if None in (t850, t700, td850):
        return None
    a, b = t850 - t700, t850 - td850
    sa = 1 if a < 6 else 2 if a <= 10 else 3
    sb = 1 if b < 6 else 2 if b <= 12 else 3
    return sa + sb


def haines_text(h):
    if h is None:
        return None
    for top, name, text in HAINES:
        if h <= top:
            return name, text
    return HAINES[-1][1], HAINES[-1][2]


def rule30(t, h, w):
    """Regra 30-30-30: temperatura ≥ 30 °C, humidade ≤ 30 %, vento ≥ 30 km/h."""
    return sum([t is not None and t >= 30, h is not None and h <= 30, w is not None and w >= 30])


# Condicionantes ao uso do fogo (DL 82/2021, na redação atual) segundo o perigo de incêndio rural do concelho.
# Resumo operacional; a Situação de Alerta/Contingência decretada pelo Governo sobrepõe-se.
PERMITIDO = ("Queima de amontoados só com autorização da câmara (período crítico) ou comunicação prévia "
             "(restante ano), registada na plataforma do ICNF. Queimadas só com autorização e acompanhamento técnico.")
PROIBIDO = ("PROIBIDAS queimas de amontoados, queimadas e fogueiras de recreio. Maquinaria só com extintores e "
            "tapa-chamas; máquinas agrícolas e florestais apenas do pôr do sol às 11 h; motorroçadoras com "
            "cabeças metálicas proibidas.")
USO_FOGO = {1: PERMITIDO, 2: PERMITIDO, 3: PERMITIDO, 4: PROIBIDO, 5: PROIBIDO}


# Fernandes, P.M. (2019). Variation in the Canadian Fire Weather Index thresholds for increasingly
# larger fires in Portugal. Forests 10(10), 838. Limiares de FWI (probabilidade 0,5) do distrito de Leiria
# a partir dos quais um incêndio tende a atingir cada dimensão.
LEIRIA_SIZE = [(27.6, "≥ 1 ha"), (43.5, "≥ 10 ha"), (50.9, "≥ 100 ha"), (56.3, "≥ 500 ha"), (58.3, "≥ 1000 ha")]
REF_FERNANDES = "Fernandes (2019), Forests 10:838 — limiares de FWI do distrito de Leiria"
REF_CALHEIROS = ("Calheiros, Benali et al. (2022), NHESS 22:4019 — o percentil 90 do DSR local identifica os dias "
                 "de meteorologia extrema associados à maior parte da área ardida")


def size_potential(value):
    """Dimensão que um incêndio tende a atingir com este FWI (Fernandes, 2019, Leiria)."""
    if value is None:
        return None
    reached = [label for limit, label in LEIRIA_SIZE if value >= limit]
    return reached[-1] if reached else "< 1 ha"


def percentile_rank(value, clima):
    """Percentil aproximado de um valor face à climatologia local (15 mai–31 out)."""
    if value is None or not clima:
        return None
    pts = sorted((int(k[1:]), v) for k, v in clima.items() if k.startswith("p"))
    if value <= pts[0][1]:
        return pts[0][0] if value >= pts[0][1] else None
    for (p0, v0), (p1, v1) in zip(pts, pts[1:]):
        if value <= v1:
            return round(p0 + (p1 - p0) * (value - v0) / (v1 - v0)) if v1 > v0 else p1
    return pts[-1][0]


# --- Linguagem da Análise Estratégica Operacional (AEO, Comando Nacional ANEPC) ---
def dead_moisture(ffmc):
    """Humidade dos combustíveis finos mortos (%) a partir do FFMC (escala do sistema canadiano)."""
    if ffmc is None:
        return None
    return 147.2 * (101.0 - ffmc) / (59.5 + ffmc)


# Secura dos combustíveis finos mortos (classes da AEO; < 8 % acrescentado como "muito elevada")
SECURA = [(18, "Baixa", "#2e9e4f"), (11, "Moderada", "#f6d21b"), (8, "Elevada", "#f07f13"),
          (0, "Muito elevada", "#d7263d")]


def secura(m):
    if m is None:
        return None
    for limit, name, color in SECURA:
        if m > limit:
            return {"nome": name, "cor": color}
    return {"nome": SECURA[-1][1], "cor": SECURA[-1][2]}


# Classes operacionais da AEO (nota técnica), para leitura de produtos PyroCast quando disponíveis
PROPAGACAO = [(100, "Baixa", "Supressão eficaz com material sapador."),
              (300, "Moderada", "Supressão eficaz com água."),
              (1000, "Elevada", "Supressão eficaz com ataque combinado terrestre e aéreo."),
              (2000, "Muito elevada", "Supressão da cabeça impossível; oportunidades nos flancos."),
              (4000, "Extrema", "Supressão impossível; estratégia defensiva para pessoas e edificado."),
              (1e9, "Excecional", "Supressão impossível; potencialmente catastrófico.")]
INTENSIDADE = [(500, "Baixa", "Fogo de superfície; supressão com material sapador."),
               (2000, "Moderada", "Fogo de superfície; supressão com meios terrestres."),
               (4000, "Elevada", "Possível fogo de copas passivo; meios aéreos ligeiros."),
               (10000, "Muito elevada", "Copas e projeções; meios aéreos pesados."),
               (30000, "Extrema", "Copas e projeções; só combate indireto."),
               (1e9, "Excecional", "Supressão impossível.")]


def tipologia(wmax, haines, gmax=None):
    """Tipologia provável do incêndio (indicativa): convectivo, vento ou topográfico."""
    if haines is not None and haines >= 5:
        return "Convectivo (atmosfera instável e seca em altitude)"
    if (wmax is not None and wmax >= 20) or (gmax is not None and gmax >= 40):
        return "Vento (alinhamento com o vento dominante)"
    return "Topográfico (encostas e linhas de água conduzem o fogo)"
