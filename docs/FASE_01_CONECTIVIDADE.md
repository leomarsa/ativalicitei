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
