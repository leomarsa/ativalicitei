# Fase 01 — Conectividade

| Módulo | Comportamento validado em ambiente isolado |
| --- | --- |
| Radar | Falhas TLS encerram a consulta sem retentativa. Há cobertura para HTTP 429, resultados parciais e recuperação da consulta anterior quando a API está indisponível. |
| Dashboard | O diagnóstico distingue tempo limite de falha de conexão. Falhas TLS encerram a tentativa, HTTP 429 permite recorrer à fonte alternativa de câmbio, e o cache preserva o último valor válido. |
| Copiloto | A suíte cobre os avisos de ausência de provedor e falha de conexão, além da orientação quando o prazo da licitação encerrou. |

A aplicação usa Requests 2.34.2 e a suíte unittest existente. O inventário do ambiente virtual confirmou APScheduler 3.11.3 e OpenPyXL 3.1.5. HTTPX, Tenacity, Pytest, BeautifulSoup, Pandas, PyMuPDF e RapidFuzz não estão instalados. O pacote transitivo httpx2 2.18.1 é distinto de HTTPX. O pip check passou.

A homologação com APIs reais continua pendente. O ambiente de validação bloqueia rede externa, utiliza o banco temporário e simula o cofre de credenciais.

O teste funcional executou uma tarefa pelo agendador APScheduler do Worker e gerou e reabriu uma planilha pelo exportador do Radar com OpenPyXL.

HTTPX e Tenacity permanecem em avaliação. Os casos desta fase foram atendidos com Requests e a política de retentativas existente. A próxima avaliação de dependências segue o roadmap, com processamento de dados na Fase 03, leitura de editais na Fase 04 e correspondência do Radar na Fase 05.
A regressão isolada aprovou 492 dos 507 casos descobertos, com 15 testes de integração externa ignorados. As variáveis de proxy foram removidas apenas do processo de teste para evitar interferência do proxy SOCKS na inicialização do SDK da Anthropic.

## Executor de desenvolvimento

Instalação opcional no ambiente virtual existente:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\validar.bat --pytest
```

A suíte usa isolamento do banco, do cofre e da rede. As variáveis de integração externa, proxy e plugins adicionais são descartadas no processo de teste. `validar.bat` continua executando a mesma suíte com unittest por padrão.

O Pytest roda com captura no nível do Python para preservar os descritores usados pelo Tcl/Tk no Windows. [Registro da incompatibilidade](https://github.com/pytest-dev/pytest/issues/10364)

## Piloto de transporte e retentativas

HTTPX 0.29.0 e Tenacity 9.2.1 foram avaliados em instalação temporária, isolada das dependências do aplicativo. O piloto com respostas simuladas respeitou Retry-After de sete segundos em HTTP 429, recuperou de HTTP 503, encerrou em HTTP 400 e distinguiu timeout de leitura. A decisão sobre o transporte do aplicativo depende da homologação das APIs reais e da comparação de cancelamento, TLS e downloads em fluxo. [Transportes do HTTPX](https://www.python-httpx.org/advanced/transports/)

## Homologação de transporte

O teste com servidor HTTPS de loopback confirmou que o HTTPX rejeita um certificado sem confiança e permite leitura em fluxo quando o certificado está explicitamente no conjunto de confiança. O download completo somou 1 MiB. A interrupção depois do primeiro bloco encerrou a resposta.

No piloto de retentativa, o primeiro HTTP 503 foi seguido de um sinal de cancelamento durante a espera. A verificação do sinal imediatamente antes da tentativa impediu uma segunda chamada ao servidor.

A sondagem pública, sem credenciais, terminou em timeout de leitura para IBGE, PNCP, Compras.gov.br, Open-Meteo, PTAX e AwesomeAPI neste ambiente. Foi feita uma chamada por fonte, com seis segundos de limite de leitura. O resultado registra a limitação do ambiente de homologação e não determina o estado desses serviços. Requests permanece no aplicativo.

## Preparação das bibliotecas de análise

| Biblioteca | Versão instalada no piloto | Verificação local |
| --- | --- | --- |
| BeautifulSoup | 4.15.0 | Leitura de tabela HTML |
| Pandas | 3.1.2 | Gravação, reabertura e agrupamento de dados em Excel |
| PyMuPDF | 1.28.2 | Extração de texto de PDF |
| RapidFuzz | 3.14.7 | Correspondência por similaridade |

O piloto usa o Python 3.14.4 do projeto com um diretório separado de dependências. O PyMuPDF permanece em avaliação até revisar as opções AGPL e comercial antes de eventual distribuição. [Licenciamento do PyMuPDF](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright)
