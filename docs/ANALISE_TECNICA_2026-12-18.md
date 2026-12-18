# Análise técnica geral — AtivaLICITEI (2026-12-18)

Revisão de desenvolvedor Python sênior sobre o código que roda no PC (branch `pc/snapshot-20261218`, versão 3.6.5,
~43 mil linhas em 90 módulos), com medições no próprio PC sobre uma **cópia** do banco real (69 MB; rede externa
bloqueada, Worker desligado). Nenhum dado real foi alterado.

## 1. Resumo

| Tema | Situação | O que foi feito nesta entrega |
|---|---|---|
| Erros "invalid command name / bad window path" | 24 ocorrências no `erros.log`, todas da mesma causa | Corrigido na raiz + rede de proteção |
| Lentidão ao trocar de tela | Copiloto forçava redesenho da janela inteira (até 0,95 s) | Corrigido |
| Abertura do programa (5,6 s no PC) | ~1,1 s só para carregar OpenPyXL/NumPy sem uso | Corrigido (import tardio) |
| Radar bloqueado "Dashboard sincronizando" | Bloqueio de propósito, podia ficar preso | Busca manual tem prioridade |
| Layout inconsistente | Título duplicado, botões Fechar + Voltar, cores do botão principal | Título duplicado corrigido; resto listado abaixo |
| Testes | 5 módulos falhando e 1 travando a regressão | 642 testes OK |
| Segurança | Sem achados críticos | Nada a corrigir |
| `KeyError: 'nvidia'` | Só no executável 3.6.1 instalado; o código-fonte já está corrigido | Publicar novo instalador |

## 2. Erros de interface (o "Erro inesperado" do Portfólio)

**Causa**: ao fechar a janela principal com uma tela integrada aberta (Portfólio, Composição, Logística, Análise), o
Tk destrói os widgets em cascata e dispara os `<Destroy>` dessas telas. Eles chamavam `_marcar_nav` → pintavam o
menu lateral já destruído (`.!frame.!frame3`), o Copiloto media o menu morto (`bad window path`), o layout adaptável
rodava um `after()` pendente sobre a janela morta (`.!frame`), e cada falha abria uma janela de erro — durante o
próprio fechamento. Reproduzido em teste automatizado.

**Correção**: `App._encerrando` (marcado no início de `destroy`) faz `_marcar_nav`, `_atualizar_lateral`, o
Copiloto e o layout adaptável ignorarem callbacks tardios; `main.widget_destruido()` reconhece o `TclError` de widget
morto e o deixa só no log, sem janela (erros de verdade continuam aparecendo). Teste:
`tests/test_estabilidade_ui.py`.

## 3. Desempenho (medido no PC)

| Medida | Antes |
|---|---|
| `import main` | 1,97 s (1,1 s = OpenPyXL + NumPy via `relatorios`) |
| Criar a janela (`App()`) | 3,65 s (~1,0 s = Copiloto) |
| Abrir Radar / WhatsApp / Automações | 1,94 / 1,38 / 0,78 s (0,3–0,95 s = Copiloto) |

- **Copiloto**: `_posicionar_avatar` chamava `update_idletasks()` (redesenha a janela inteira, não só o avatar) a
  cada troca de tela e a cada `<Configure>` — 956 eventos só na abertura. Agora `_agendar_posicao()` agrupa tudo num
  cálculo único 40 ms depois, quando a tela já está pronta.
- **Imports**: `relatorios` carrega o OpenPyXL só na primeira exportação/importação; `radar_versao` carrega o
  `httpx` só na consulta (que já era em segundo plano).
- **Dashboard**: o relógio consultava o banco e redesenhava a cada segundo e os indicadores recalculavam todas as
  cotações a cada 5 min mesmo com o Dashboard escondido. Agora só quando está à vista.
- Observação sobre as medições: no Python 3.14 o `cProfile` soma o tempo de todas as threads; por isso a consulta de
  versão no GitHub e a espera do Radar apareciam como gargalo, mas já rodam em segundo plano.

**Próximos ganhos possíveis** (não feitos): `radar.TelaBusca._restaurar` (0,44 s ao abrir o Radar), montagem do
Portfólio (`_aba`, 0,26 s), e `requests` + `httpx` + `urllib3` carregados juntos (~0,5 s; padronizar num só cliente
HTTP).

## 4. Layout e botões

Capturas de todas as telas principais em 1366×768:

- **Corrigido**: título duplicado no topo das páginas integradas (ex.: "Composição de custos" duas vezes).
- **Botões de fechar duplicados**: páginas integradas têm "Voltar" no rodapé e várias ainda têm "Fechar"/"Cancelar"
  próprios (Configurações tem Salvar + Fechar + Voltar). Recomendo remover o "Fechar" interno tela a tela, conferindo
  a confirmação de alterações não salvas de cada uma.
- **Cor do botão principal**: convivem o verde (#16A34A: "+ Novo trajeto", "+ Nova automação", "Salvar
  configuração") e o verde-petróleo ("Buscar licitações", "Novo cadastro", "+ Nova despesa", "Salvar"). Precisa de
  uma decisão de identidade visual: qual é o botão principal.
- **Excluir**: vermelho em Portfólio/Logística/Despesas, neutro em Automações.
- **Balão do Copiloto** cobre o canto inferior esquerdo do conteúdo por 12 s ao entrar em cada tela (ex.: contador
  do Portfólio). Vale reposicioná-lo ou reduzir o tempo.

## 5. Qualidade do código

- **Complexidade**: média B (5,9), mas 24 funções com complexidade F (>40): `analise_ia.gerar_relatorio` (130),
  `automacao_dados.validar` (123), `automacao._executar` (95), `copiloto_contexto.resumo_cotacao` (84),
  `relatorio_estrategico.exportar_excel` (79). São as candidatas a dividir, sempre com teste antes.
- **Módulos grandes de interface** (`radar.py` 2,7 mil linhas, `logistica.py`, `main.py`, `dashboard.py` ~1,7–1,9
  mil): misturam montagem de tela, regras e acesso a dados. A separação `*_dados.py` / `*_calc.py` / `*_ui.py`, já
  usada em Despesas, Logística e Radar, deveria ser o padrão de todos.
- **Pontos fortes**: dinheiro em `Decimal` gravado como texto, migrações numeradas com backup, conexão SQLite por
  thread com WAL e `busy_timeout`, consultas parametrizadas, regressão isolada da máquina real.
- **Ruff** (regras de erro e segurança): nenhum bug real. Os avisos de SQL montado com f-string montam só nomes de
  colunas fixos do código; os valores vão sempre por parâmetro. Os avisos de laço/lambda (B023) são falsos positivos
  (a lambda é usada na mesma iteração).
- **Arquivos com CRLF e LF misturados** no repositório: configurar `.gitattributes` evita diffs gigantes.

## 6. Segurança

- Credenciais no cofre (AES-256-GCM, chave protegida pelo DPAPI) e no Gerenciador de Credenciais; nada no banco.
- Webhook do WhatsApp: token obrigatório comparado com `hmac.compare_digest`, limite de tamanho do corpo, padrão
  `127.0.0.1`. Ao escolher `0.0.0.0` o receptor fica exposto na rede local sem TLS: manter só atrás de um proxy HTTPS.
- Nenhum segredo encontrado no código publicado.

## 7. Processo

- **O PC roda o executável 3.6.1**, não o código atual (o `KeyError: 'nvidia'` do log só existe nele). Gerar e
  publicar o instalador a partir desta versão.
- O código do PC ficou à frente do GitHub (16 arquivos). Publicar cada entrega numa branch e juntar em `main` evita
  perder trabalho e conflitos (hoje há 19 branches abertas).
- Rodar `validar_isolado.py` antes de cada instalador: a regressão estava travando no teste do Copiloto, então
  falhas novas passavam despercebidas.
