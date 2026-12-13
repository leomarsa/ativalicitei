# Central de Conectividade e Modo Offline (versão 3.4)

O AtivaLICITEI verifica a internet de forma contínua e separa três situações que antes pareciam iguais:
**sem internet**, **serviço fora do ar** e **erro de autenticação, crédito ou limite de uma API**.

## Como o diagnóstico funciona
- Resolução DNS e requisição HTTPS em vários destinos (não apenas ping), com TLS sempre verificado e o proxy
  do sistema respeitado.
- Estados da conexão: **ONLINE**, **INSTÁVEL** (latência alta ou poucos destinos respondendo), **OFFLINE**,
  **VERIFICANDO** e **INDETERMINADO** (por exemplo, certificado não verificado por inspeção da rede).
- Uma conexão lenta nunca é tratada como offline.
- Parâmetros (Configurações › Conectividade e modo offline): monitoramento a cada 60 s, conexão 5 s, leitura
  15 s, validade do diagnóstico 30 s, latência boa até 300 ms, atenção até 800 ms, acima disso alta, 2 novas
  tentativas com espera progressiva, circuit breaker (3 falhas → pausa de 120 s) e retenção de 30 dias.
- Um único diagnóstico por vez; os demais pedidos aguardam o resultado. O estado fica no banco e é compartilhado
  entre o programa e o Worker.

## Estados dos serviços
DISPONÍVEL, INDISPONÍVEL, TEMPO ESGOTADO, LIMITE DE REQUISIÇÕES (429), ERRO DE AUTENTICAÇÃO (401/403) e NÃO
CONFIGURADO. Os provedores de IA são verificados apenas pela listagem de modelos (gratuita): **nenhuma chamada
paga é feita no diagnóstico**. Chaves vão no cabeçalho, nunca na URL, e não são gravadas.

## Comportamento sem internet
| Módulo | O que acontece |
|---|---|
| Radar Licitei | Antes de consultar PNCP/Compras aparece “Sem acesso à internet” com **Tentar novamente**, **Consultar cache** e **Fechar**. Uma queda no meio da consulta preserva o último cache completo e nunca indica conclusão. |
| IA | As chamadas em nuvem ficam suspensas; não há troca de provedor numa queda geral e o provedor não é penalizado. O motor Python continua calculando; nenhuma resposta é inventada. |
| Copiloto | Modo offline com aviso discreto; só recursos locais. Os recursos externos voltam sozinhos na reconexão. |
| WhatsApp | A fila persistente é mantida, sem gastar tentativas e sem duplicar. “Sem internet”, “instância desconectada” e “servidor Evolution fora do ar” são mensagens diferentes. Envio com resultado incerto (tempo esgotado depois do envio) vai para revisão humana, sem reenvio automático. |
| Worker | Suspende Radar automático, fila e consulta do WhatsApp, registra o motivo uma vez e retoma na reconexão. |
| Dashboard | Mostra o último clima e dólar válidos com a data, marcados “Offline · dados desatualizados”. |

## Rodapé e Central
O ponto no rodapé fica verde (internet), amarelo (instável), vermelho (sem internet) ou cinza (verificando ou
não verificado). Clique nele para abrir a **Central de Conectividade**: estado geral, latência, DNS, HTTPS, proxy,
última verificação, serviços (PNCP, Compras.gov.br, IBGE, clima, dólar, provedores de IA e Evolution API) e os
botões Testar conexão, Atualizar serviços, Histórico, Configurações e Fechar.

## Banco de dados (esquema 19)
`conectividade_config` (parâmetros), `conectividade_estado` (último estado por serviço, compartilhado entre
processos) e `conectividade_eventos` (data, serviço, estado, latência, tipo de falha, recuperação e mensagem
sanitizada). Nenhum token, cabeçalho ou parâmetro de URL é armazenado.
