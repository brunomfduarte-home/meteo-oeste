# Meteorologia · SMPC Óbidos

Painel de apoio à decisão (Streamlit) e reanálise agendada (GitHub Actions).

- `smpc_meteo.py`: recolhe os avisos do IPMA (Leiria) e os modelos GFS, ECMWF, NOAA GEFS e ECMWF ENS através do Open-Meteo, e guarda `snapshot.json` no ramo `meteo-data`.
- `storm.py`: quando há sinal de vento forte ou um aviso IPMA de vento ou agitação marítima, segue o centro da depressão (ECMWF, GFS, ICON e os dois ensembles) e agrupa os membros em cenários de trajetória. Recalcula no máximo de 6 em 6 h, com pedidos sequenciais numa grelha de 3°.
- `observations.py`: últimas observações das estações IPMA até 40 km de Óbidos (vento médio, chuva em 1, 6 e 24 h, pressão) e verificação de ECMWF, GFS e ICON nas últimas 12 h. Só destaca um modelo quando as observações o sustentam: menor erro no vento com pelo menos 20 % de margem, sem ser pior na pressão. Alerta quando a chuva observada passa um critério do IPMA. A API aberta do IPMA não publica rajadas.
- `notify.py`: envia por ntfy e/ou Telegram só as alterações face à execução anterior, e avisa quando uma fonte falha 3 vezes seguidas.
- `app.py`: lê o snapshot. Se a tarefa agendada estiver atrasada mais de 95 min, recalcula no painel (sem trajetórias). Sem análise válida até 6 h, mostra **SEM DADOS** com ligação ao IPMA.

## Secrets (Settings → Secrets and variables → Actions)

| Secret | Uso |
|---|---|
| `SMPC_NTFY_TOPIC` | Tópico ntfy. Use um nome longo e difícil de adivinhar: num servidor público, qualquer pessoa que saiba o nome pode ler e publicar no tópico |
| `SMPC_NTFY_SERVER`, `SMPC_NTFY_TOKEN` | Opcionais: servidor ntfy próprio e token de acesso |
| `SMPC_TELEGRAM_TOKEN`, `SMPC_TELEGRAM_CHAT` | Opcionais: bot e chat do Telegram |

Sem secrets configurados, a reanálise corre na mesma, mas não envia alertas.

## Cadência fiável

O GitHub não garante as execuções agendadas: neste repositório têm corrido 1 a 3 vezes por dia, em vez de todas as horas. Para ter uma cadência horária, dispare o workflow a partir de um agendador externo (por exemplo, cron-job.org ou uma automação do Home Assistant) com um token *fine-grained* que tenha só a permissão **Actions: read and write** neste repositório:

```
POST https://api.github.com/repos/brunomfduarte-home/meteo-oeste/actions/workflows/smpc-meteo.yml/dispatches
Authorization: Bearer <token>
Accept: application/vnd.github+json

{"ref": "main"}
```

Para testar as trajetórias sem tempestade em curso: Actions → *Meteorologia SMPC Óbidos* → *Run workflow* → assinalar «Calcular trajetórias».
