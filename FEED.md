# Feed meteorológico para a Plataforma de Gestão SMPC Óbidos

URL (atualizado em cada reanálise, de hora a hora e de 15 em 15 min em vigilância reforçada):

    https://raw.githubusercontent.com/brunomfduarte-home/meteo-oeste/meteo-data/feed.json

- Público, com CORS aberto (`Access-Control-Allow-Origin: *`) e cache de 5 min: pode ser lido com `fetch()` no navegador.
- Vem do GitHub, não do Streamlit: funciona mesmo com o painel a dormir.
- Apoio à decisão; não substitui os avisos do IPMA.

## Campos principais (versão 1)

| Campo | Conteúdo |
|---|---|
| `gerado_em` | Hora da reanálise (ISO 8601, UTC). Se tiver mais de 95 min → mostrar "atrasado"; mais de 6 h → **SEM DADOS** com ligação ao IPMA (`validade`). |
| `estado` | Nível mais alto nas próximas 72 h (`nivel` 0–3, `nome`, `cor`, `resumo`) e `agora` (avisos IPMA em vigor). |
| `avisos_ipma[]` | Avisos IPMA do distrito de Leiria: `fenomeno`, `nome`, `cor`, `inicio`, `fim`, `descricao`, `em_vigor`. |
| `risco_72h[]` | Por parâmetro IPMA: `nome`/`cor` do nível, `probabilidade` por nível (ensembles), `evidencia`. |
| `previsao_3_dias[]`, `antevisao_7_dias[]` | Por dia: chuva (dia, 1 h, 6 h), vento médio, rajada, temperatura máx./mín., cada um com `provavel`, `gravoso`, `nome`, `cor`; `trovoada_modelos`; `confianca`. |
| `observado[]` | Estações IPMA próximas: temperatura, vento, rajada, chuva, humidade, pressão, hora. |
| `nowcast[]` | Frases observado vs previsto. |
| `ligacoes` | Painel completo e avisos IPMA. |

Cores dos níveis: Sem aviso `#2e9e4f` · Amarelo `#f6d21b` · Laranja `#f07f13` · Vermelho `#d7263d`.
