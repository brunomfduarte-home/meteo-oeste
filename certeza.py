"""Critério de certeza para anunciar um possível aviso meteorológico (painel, relatórios e bot).

Pedido do SMPC: não avisar e depois não ocorrer. Só se anuncia o nível em que
- a probabilidade média dos ensembles é ≥ PROB e a maioria dos modelos determinísticos também o atinge; ou
- sem ensembles para o parâmetro (ondas, chuva em 1 h), ≥ PROB dos modelos o atingem, com um mínimo de MODELOS.
Os cenários menos prováveis continuam no relatório técnico e no detalhe do painel, sem destaque.
"""
PROB = 0.8
MAIORIA = 0.5  # mais de metade dos modelos determinísticos
MODELOS = 3


def cumpre(prob, niveis, k):
    """prob: probabilidade do nível k nos ensembles (None se não houver); niveis: nível de cada modelo determinístico."""
    share = sum(lv >= k for lv in niveis) / len(niveis) if niveis else 0
    if prob is None:
        return len(niveis) >= MODELOS and share >= PROB
    return prob >= PROB and share > MAIORIA


def nivel(item):
    """Nível (0 a 3) muito provável de um parâmetro de report["risk"]["items"], só pela previsão."""
    p = item.get("probability") or None
    niveis = [d.get("level") or 0 for d in (item.get("deterministic") or {}).values()]
    return max((k for k in (1, 2, 3) if cumpre((p.get(str(k), p.get(k)) or 0) if p else None, niveis, k)), default=0)
