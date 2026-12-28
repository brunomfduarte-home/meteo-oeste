# Meteorologia · SMPC Óbidos

Painel de apoio à decisão (Streamlit) e reanálise agendada (GitHub Actions).

## Parâmetros (todos os avisos meteorológicos do IPMA)

Definidos em `params.py`, com os critérios do IPMA para o distrito de Leiria:

| Parâmetro | Critério IPMA (Amarelo / Laranja / Vermelho) | Como é previsto |
|---|---|---|
| Vento · **rajada máxima** | 70–90 / 91–130 / >130 km/h | rajada a 10 m (é o critério do continente) |
| Vento · velocidade média | sem critério no continente (informativo) | vento médio a 10 m |
| Precipitação 1 h / 6 h | 10–20 / 21–40 / >40 mm · 30–40 / 41–60 / >60 mm | precipitação |
| Trovoada | qualitativo (fenómenos localizados, severos, extremos) | CAPE ≥ 400 J/kg com chuva ≥10/20/40 mm/1 h ou rajada ≥70/90 km/h |
| Neve (cota < 1000 m) | 1–5 / 6–15 / >15 cm | acumulação em 24 h |
| Nevoeiro | duração ≥48 / ≥72 / ≥96 h | horas seguidas com visibilidade < 1000 m |
| Tempo quente (Leiria) | Tmax 31–35 / 36–40 / >40 °C durante ≥ 48 h | Tmax diária em 2 dias seguidos |
| Tempo frio (Leiria) | Tmin −1 a −3 / −4 a −6 / < −6 °C durante ≥ 48 h | Tmin diária em 2 dias seguidos |
| Agitação marítima | potência das ondas (Hs² × T/2) 80–150 / 150–350 / >350 kW/m | MF-Wave, ECMWF WAM e GFS-Wave ao largo da Foz do Arelho |

Toque ou clique num ponto de um meteograma: aparece uma linha vertical nessa hora e, por baixo, os valores dessa hora (cada modelo, o observado e o resumo de todos os parâmetros, com o mais provável e o mais gravoso). Duplo toque para limpar.

Nos gráficos: **verde = mais provável**, **vermelho tracejado = mais gravoso**, faixa azul = 80 % dos membros dos ensembles, preto = observado (nowcast), pontilhado = modelos determinísticos.

## Relatório executivo (PDF)

Botão «📄 Relatório executivo · 3 dias + antevisão a 7 dias (PDF)» no topo do painel (`report.py`): uma página A4 com os logótipos do SMPC e do Município, o estado geral a 72 h, os avisos IPMA em vigor no distrito de Leiria, um quadro dia a dia (hoje, amanhã, depois de amanhã) com chuva no dia, chuva máxima em 1 h, vento médio, rajada, trovoada e temperatura mínima/máxima (valor mais provável e, entre parênteses, o mais gravoso; cor pelo nível IPMA e ⚠ quando o cenário mais gravoso atinge um nível de aviso), um gráfico de 72 h com 00h e 12h e uma linha a separar os dias, a antevisão a 7 dias (chuva, rajada, temperatura, trovoada e confiança) e as medidas a tomar. O painel mostra a mesma antevisão a 7 dias por baixo do quadro-resumo. Logótipos em `assets/`.

## Mapa · observações e avisos

`mapa.py` (primeiro separador do painel): mapa com zoom para a região de Óbidos com as **estações IPMA até 75 km e os valores observados** escritos em cada uma (resumo de vento médio, chuva em 1 h e temperatura, ou um parâmetro à escolha: vento, chuva 1/6/24 h, temperatura e mínima/máxima de 24 h, humidade, pressão). Na chuva e na temperatura máxima, a cor do ponto segue os limiares IPMA. Mapa base OpenFreeMap Liberty (OpenStreetMap, sem chave) com uma máscara ligeira por distrito na cor do aviso IPMA em terra (verde sem aviso) e, para a agitação marítima, uma faixa opaca e discreta de 4 km no mar ao longo da costa de cada distrito com a cor do aviso (sem os estuários do Tejo e do Sado), como no mapa do IPMA (agora, 24 h ou 72 h). O concelho de Óbidos está em destaque. Por baixo do mapa, o radar Windy (última hora observada e próxima hora prevista), com ligação ao radar oficial do IPMA. Limites administrativos: CAOP (Direção-Geral do Território), simplificados em `data/regiao.geojson`.

## Nowcast: as previsões estão a verificar-se?

`nowcast.py` compara, nas últimas 6 h, o observado nas estações IPMA mais próximas do litoral (Cabo Carvoeiro, Santa Cruz) e do interior (Rio Maior, Alcobaça) com o previsto **para o local de cada estação** por ECMWF, GFS e ICON: vento médio, precipitação e temperatura. Comparar com a previsão do ponto de Óbidos misturaria diferenças entre litoral e interior. O painel mostra um **quadro-resumo** com, por parâmetro, o nível a 72 h, o mais provável, o mais gravoso, a probabilidade, o observado agora e o estado da verificação («a verificar-se», «acima» ou «abaixo do previsto»). Rajadas, visibilidade, descargas elétricas e ondas não têm observação na API aberta do IPMA: o painel liga às descargas elétricas do IPMA, ao Blitzortung e às boias MONICAN do Instituto Hidrográfico.

- `smpc_meteo.py`: recolhe os avisos do IPMA (Leiria) e os modelos GFS, ECMWF, NOAA GEFS e ECMWF ENS através do Open-Meteo, e guarda `snapshot.json` no ramo `meteo-data`.
- `storm.py`: quando há sinal de vento forte ou um aviso IPMA de vento ou agitação marítima, segue o centro da depressão (ECMWF, GFS, ICON e os dois ensembles) e agrupa os membros em cenários de trajetória. Recalcula no máximo de 6 em 6 h, com pedidos sequenciais numa grelha de 3°.
- `observations.py`: últimas observações das estações IPMA até 40 km de Óbidos (vento médio, chuva em 1, 6 e 24 h, pressão) e verificação de ECMWF, GFS e ICON nas últimas 12 h. Só destaca um modelo quando as observações o sustentam: menor erro no vento com pelo menos 20 % de margem, sem ser pior na pressão. Alerta quando a chuva observada passa um critério do IPMA. A API aberta do IPMA não publica rajadas.
- `risk.py`: avaliação a 0–72 h por parâmetro com critério IPMA: cenário mais provável (mediana dos ensembles), cenário mais gravoso (percentil 90 ou o modelo determinístico mais alto), probabilidade de cada nível e concordância entre os modelos determinísticos (ECMWF, GFS, ICON, Météo-France), os ensembles (ECMWF ENS, NOAA GEFS), o aviso IPMA e as observações.
- `meteogram.py`: séries horárias de -24 h a +168 h para os meteogramas do painel.
- `events.json` / `events.py`: eventos extremos passados com consequências registadas e fontes, comparados com o cenário mais gravoso previsto. O SMPC pode acrescentar os seus registos.
- `notify.py`: envia por ntfy e/ou Telegram o risco **Amarelo ou superior** previsto nas próximas 72 h, uma vez por cada subida de nível, e o fim de um risco Laranja ou superior. A mensagem inclui a probabilidade, a concordância entre os modelos, o aviso IPMA, o observado, a referência histórica e a trajetória da depressão. Também avisa quando uma fonte falha 3 vezes seguidas.
- `app.py`: lê o snapshot. Se a tarefa agendada estiver atrasada mais de 95 min, recalcula no painel (sem trajetórias). Sem análise válida até 6 h, mostra **SEM DADOS** com ligação ao IPMA.

## Canal público (Telegram e/ou ntfy)

A mensagem que os canais publicam (PT + EN) aparece também nos separadores «Comunicado à população» e «Eventos ao ar livre», para copiar ou descarregar.

`official.py` reúne os avisos do IPMA para Leiria (todos os fenómenos) e envia-os numa mensagem em português e inglês, com uma medida de autoproteção por fenómeno e a ligação «Acompanhe os avisos meteorológicos». Regra contra repetição: os avisos do mesmo fenómeno e nível que se sobrepõem são agrupados, e ajustes de horas, prolongamentos e reemissões no mesmo período ou dia não voltam a ser notificados. Um agravamento é sempre notificado. Os técnicos recebem também, no ntfy interno, os avisos IPMA (Amarelo, Laranja e Vermelho) de agitação, calor, frio, trovoada, nevoeiro e neve, sem repetição.

| Secret | Uso |
|---|---|
| `SMPC_PUBLIC_TELEGRAM_TOKEN` | Token do bot do Telegram, que tem de ser administrador do canal |
| `SMPC_PUBLIC_TELEGRAM_CHAT` | ID do canal (`-100…`), visível no endereço do canal no Telegram Web |
| `SMPC_NTFY_PUBLIC_TOPIC` | Opcional: tópico ntfy público |

Sem estes segredos não é publicado nada no canal público. Antes de os configurar, desligue o bot antigo para evitar mensagens duplicadas.

## Secrets (Settings → Secrets and variables → Actions)

Desde 28/12/2026 os alertas dos técnicos saem no Telegram, pelo assistente do SMPC, que lê os dados publicados por esta tarefa. O workflow deixou de passar o tópico ntfy aos alertas.

| Secret | Uso |
|---|---|
| `SMPC_NTFY_TOPIC` | Tópico ntfy. Use um nome longo e difícil de adivinhar: num servidor público, qualquer pessoa que saiba o nome pode ler e publicar no tópico |
| `SMPC_NTFY_SERVER`, `SMPC_NTFY_TOKEN` | Opcionais: servidor ntfy próprio e token de acesso |
| `SMPC_TELEGRAM_TOKEN`, `SMPC_TELEGRAM_CHAT` | Opcionais: bot e chat do Telegram |

Sem secrets configurados, a reanálise corre na mesma, mas não envia alertas.

## Vigilância reforçada (antecipação)

Cada análise decide se há motivo para vigiar mais de perto. Os motivos são:

- risco previsto em qualquer parâmetro;
- cenário mais gravoso a 70 % ou mais do limiar Amarelo;
- 10 % ou mais de probabilidade de Amarelo;
- aviso IPMA nas próximas 72 h;
- chuva observada de 5 mm/h ou mais;
- depressão em seguimento.

Em vigilância reforçada, a análise corre a cada **15 minutos**. Em tempo calmo, corre de hora a hora: o agendador dispara de 15 em 15 min e as execuções intermédias terminam logo. Quando passa a ser possível o nível seguinte, Laranja ou Vermelho (10 % ou mais de probabilidade, ou cenário mais gravoso nesse nível), os técnicos recebem um **pré-aviso** antes da confirmação.

## Arquivo de episódios

Durante a vigilância reforçada, e até 12 h depois de ela terminar, cada análise é guardada no ramo `meteo-arquivo` (`episodios/<id>/`). Cada registo inclui a previsão por parâmetro, os avisos IPMA, o observado nas estações e as notificações enviadas. Os meteogramas completos são guardados a cada 3 h. O resumo (`resumo.json`) indica a antecedência dos alertas, os pré-avisos, os picos observados e o previsto vs. observado. No campo `consequencias` o SMPC pode registar as ocorrências, e o arquivo mantém o que lá estiver. O painel mostra tudo no separador «Histórico de episódios».

## Cadência fiável

O GitHub não garante as execuções agendadas: neste repositório têm corrido 1 a 3 vezes por dia, em vez de todas as horas. Para ter uma cadência horária, dispare o workflow a partir de um agendador externo (por exemplo, cron-job.org ou uma automação do Home Assistant) com um token *fine-grained* que tenha só a permissão **Actions: read and write** neste repositório:

```
POST https://api.github.com/repos/brunomfduarte-home/meteo-oeste/actions/workflows/smpc-meteo.yml/dispatches
Authorization: Bearer <token>
Accept: application/vnd.github+json

{"ref": "main"}
```

Agende o disparo **de 15 em 15 minutos**: a vigilância reforçada depende disso.

Para testar as trajetórias sem tempestade em curso: Actions → *Meteorologia SMPC Óbidos* → *Run workflow* → assinalar «Calcular trajetórias».

## Antevisão de avisos e certeza

`antevisao_avisos.py` escreve, nos três relatórios e no destaque do painel (`destaque.py`), os avisos do IPMA emitidos e as previsões «com critérios para aviso meteorológico». Uma previsão só é anunciada quando é muito provável, pela regra de `certeza.py`: probabilidade média dos ensembles de 80 % ou mais e a maioria dos modelos no mesmo nível; sem ensembles (ondas, chuva em 1 h), 80 % ou mais dos modelos, com um mínimo de três. Os valores mudam-se no topo desse ficheiro. A análise grava o resultado em `certain` (por parâmetro, até às 72 h) e em `trend` (das 72 h às 168 h, `tendencia.py`). O nome da tempestade (`tempestade.py`) só aparece quando consta de um comunicado do IPMA em vigor para o continente.

No relatório de eventos escolhem-se o período (horas, dia, noite ou ambos), a inclusão da agitação marítima e o local, no mapa; por defeito, a cerca da muralha da vila de Óbidos.
