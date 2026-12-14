# Fase 00 — Auditoria e preparação

A cópia oficial em Windows usa Python 3.14.4 e interface Tkinter/TTK. A verificação de consistência do pip passou. O backup completo da árvore preservou o ambiente virtual, arquivos históricos e dados locais. O backup consistente do SQLite passou no `integrity_check` e ficou no esquema 18. Os arquivos do perfil foram preservados separadamente. O Gerenciador de Credenciais do Windows permaneceu intacto.

## Dependências avaliadas

| Biblioteca | Situação e decisão |
| --- | --- |
| HTTPX e Tenacity | Manter Requests e a política atual de retentativas até a Fase 01 demonstrar necessidade de troca. A dependência transitiva instalada `httpx2` é distinta de HTTPX. |
| Pytest | Manter a suíte existente em unittest durante a linha de base. |
| BeautifulSoup | Avaliar apenas para fontes HTML com necessidade comprovada. |
| Pandas | Medir volume e custo na Fase 03 antes de introduzir. |
| PyMuPDF | Comparar com pypdf na Fase 04 e conferir a compatibilidade de licenciamento antes de adotar. |
| RapidFuzz | Avaliar na Fase 05 com exemplos reais de correspondência e falsos positivos. |
| APScheduler e OpenPyXL | Já declarados e instalados. Aproveitar as integrações existentes. |

O manifesto também declara OpenAI, Anthropic, ReportLab, Pillow, cryptography e tzdata. Nenhuma biblioteca foi instalada nesta auditoria.

## Sincronização e riscos

A pasta oficial não contém metadados Git. Entre 19 arquivos comparados com a main, 13 divergiam e seis coincidiam. A branch remota `dev/roadmap-estabilidade` foi criada a partir de `f9d81c40b39ad366191eda40575a5db4b8577692`. Antes de publicar, reconciliar o código local com essa base e revisar o conjunto de arquivos do commit. Manter a outra cópia de trabalho em C:\workspace separada. A resolução de github.com pelo Git local falhou no ambiente de auditoria.

O Radar já limita retentativas e respeita a pausa após HTTP 429. Na Fase 01, revisar a classificação de falhas de certificado, timeout e conexão e verificar o comportamento dos fluxos do Radar, Dashboard e Copiloto com serviços indisponíveis. Validar por testes isolados antes de alterar dependências.

## Resultado da regressão

A suíte isolada descobriu 504 casos. Foram aprovados 489 e ignorados 15, sem falhas. A validação usou SQLite temporário, cofre simulado e conexões externas bloqueadas. O Git local voltou a reportar falha de resolução de github.com.

## Início da Fase 01

O cliente do Radar identifica falhas TLS como erros de certificado, encerra a requisição sem retentativas e mantém a verificação HTTPS habilitada. O teste simulado confirma uma única tentativa e nenhuma espera. O comportamento existente para timeout, conexão e HTTP 429 passou nos testes do cliente HTTP.
A regressão após a correção descobriu 505 casos, com 490 aprovados e 15 integrações externas ignoradas.
