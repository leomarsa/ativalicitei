# Detalhes do edital — Radar Licitei

Proposta implementada na branch de desenvolvimento de 21/12/2026, com Tkinter/TTK e paleta existente. Não é uma nova versão publicada.

## Fluxo do operador

1. No Radar, abra um edital. O cabeçalho exibe identificação, órgão, modalidade e situação classificada pelos dados oficiais. O favorito usa o cadastro local existente.
2. Consulte valor estimado (não confundir com custo de compra), encerramento, município/UF e quantidades de itens e documentos armazenados. A situação e a indicação de prazo são reavaliadas a cada minuto.
3. Em Visão geral, confira o objeto e datas de publicação, abertura e encerramento. Expanda os dados complementares; use o portal oficial para conferir o edital.
4. Em Itens, consulte valores e quantidades oficiais, selecione itens ou use os compatíveis com o portfólio. A ação de cópia abre a tela de importação, não cria registros sem confirmação.
5. Em Documentos, baixe um ou todos os anexos ativos, abra arquivo/pasta e recarregue os dados oficiais. A faixa de registros acompanha a lista e o número de arquivos locais existentes.
6. Em Análise IA, utilize o provedor configurado. A análise com o documento ausente exige confirmação (comportamento existente). Não altera preços nem envia propostas.
7. No rodapé: Voltar retorna à origem (busca ou Dashboard); Voltar da importação preserva os detalhes quando a importação partiu deles. O acesso pelo menu Radar abre a busca.
8. Em Enviar PDF pelo WhatsApp, escolha um contato ativo e autorizado e confirme Gerar e enfileirar PDF. A conexão precisa estar ativa e com URL, instância e chave configuradas. O arquivo é um **resumo informativo**, não o PDF original do edital; anexos originais permanecem no portal e na aba Documentos. O PDF contém objeto, identificação, prazos, valores oficiais, itens e títulos dos documentos consultados. Não inclui preços internos, credenciais, análise IA, caminhos locais ou conteúdo original dos anexos. O envio aparece no histórico do WhatsApp Connect como pendente; o Worker existente processa a fila com as mesmas regras de autorização, limite e reenvio. A confirmação da fila não significa que o WhatsApp já entregou a mensagem.

## Interface adaptativa

- Quatro cartões na faixa superior em janelas largas, dois por linha quando a largura da área útil é inferior a 960 px.
- Visão geral em duas colunas: objeto e cronograma à esquerda, dados oficiais à direita; empilhamento abaixo de 680 px e rolagem vertical.
- Rodapé fixo, com grupos de ações em linhas distintas quando necessário; a aba Documentos reorganiza sua barra de comandos em resoluções compactas.
- Identidade visual, navegação lateral e Copiloto IA existentes permanecem inalterados.

## Dados, segurança e dependências

- Sem migração SQLite, alteração de cálculos ou novos provedores. O resumo utiliza ReportLab, presente em requirements.txt. A fila usa whatsapp_dados e o Worker já existentes.
- O PDF permanece na pasta exports/radar para reenvio; arquivo incompleto ou não aceito pela fila é removido. Antes de enfileirar, a autorização é checada novamente. Cancelamento antes da fila não dispara envio.
- Testes usam SQLite temporário, credenciais simuladas e transporte HTTP falso. Nenhum WhatsApp real, PNCP real ou IA externa foi acionado.

## Homologação Windows antes de integrar e distribuir

1. Conferir base local e GitHub. Fazer backup de código, SQLite e configurações sem publicá-los.
2. Executar validar.bat/validar_isolado.py com display. Em 1366×768 e 1920×1080, com DPI 100%, 125% e 150%, confirmar que todos os botões estão visíveis e que textos longos, tabelas e abas rolam.
3. Testar Favoritar, Voltar (busca/Dashboard) e cópia para cotação com retorno aos detalhes, dados complementares e portal oficial. Confirmar atualização após recarregar itens/documentos.
4. Testar download e abertura de anexo, análise via conexão configurada, cancelamento da seleção de destinatário e PDF enviado **somente a um contato de teste autorizado**. Acompanhar a entrega na fila; testar integration desligada e falha do envio.
5. Recompilar e validar o EXE e o setup após aprovação; não sobrescrever o banco ou as credenciais da instalação.

Regressão Linux: 669 testes, 561 aprovados, 108 ignorados (display/ambiente/integrações opt-in), sem falhas. O ambiente não disponibilizava display Tk para homologação visual e não era o Windows do usuário.
