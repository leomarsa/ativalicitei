# Inicialização e tela de carregamento (v3.6.6)

## Fluxo

1. `main.py` importa só o leve: `tkinter`, `paths`, `creditos`, `estilo` e `calculos`. Os módulos das telas
   (Dashboard, Radar, Cotações, Copiloto…) ficam para depois, em `carregar_modulos(grupo)`.
2. `main()` ativa a escala do Windows (`SetProcessDpiAwareness`), cria `App(inicializar=False)` (janela principal
   oculta com `withdraw()`) e abre `TelaCarregamento` (`tela_carregamento.py`).
3. `iniciar_com_carregamento()` conduz o gerador `App.etapas_inicializacao()` pelo laço de eventos do Tk: cada etapa
   roda numa chamada `after_idle`, a tela é redesenhada entre elas e o Tk continua respondendo.
4. Ao terminar a última etapa, a tela mostra 100 %, `App.revelar()` mostra a janela principal já maximizada e
   montada, e só então a tela de carregamento é fechada.
5. Primeiro uso: o cadastro do Emitente (`logistica.solicitar_primeiro_emitente`) abre depois que a janela
   principal está visível.

| Etapa (mensagem) | % ao iniciar | O que faz |
|---|---|---|
| Carregando componentes do sistema… | 0 | `database`, Radar de versões, layout adaptável, ícones |
| Carregando cotações, custos e relatórios… | 8 | mapa de cotação, licitações, fornecedores, despesas, logística, relatórios |
| Carregando Radar, Dashboard e Análise IA… | 20 | `analise_ia`, `dashboard`, `radar`, `copiloto` |
| Preparando o banco de dados… | 32 | `database.inicializar()`: cria ou migra (com backup antes de migrar) |
| Protegendo as credenciais… | 45 | cofre de credenciais (chave mestra DPAPI, migração das chaves antigas) |
| Carregando preferências… | 50 | estilo, ícone, densidade visual (`ui_densidade`) |
| Montando a interface… | 56 | menu, lateral, mapa de cotação, atalhos |
| Carregando licitações… | 70 | licitação ativa (`licitacao_ativa`) |
| Preparando o assistente Copiloto… | 78 | avatar e dicas |
| Preparando a tela inicial… | 85 | Dashboard (tela inicial) e agenda do Worker |
| Pronto. | 100 | janela principal visível |

Os percentuais refletem etapas concluídas; os pesos vêm da medição no PC (importações ~35 %, banco ~15 %, montagem
~50 %). `App.tempos_inicializacao` guarda a duração real de cada etapa para diagnóstico.

## Regras preservadas

- Tudo roda na thread principal: widgets Tkinter e a conexão SQLite da interface (`database._conexao`) continuam
  sendo da thread principal. Não há atrasos artificiais.
- Radar, clima, câmbio e verificação de versão continuam nas threads próprias (Dashboard, `RadarVersao`); a abertura
  não espera a rede e conclui sem internet.
- `python main.py --worker` (e `AtivaLICITEI.exe --worker`) segue direto para o Worker, sem criar Tk.
- `App()` sem argumentos (testes, uso direto) executa todas as etapas de forma síncrona e revela a janela.
- Acesso externo a `main.database`, `main.dashboard`… antes da abertura carrega os módulos sob demanda (`__getattr__`
  do módulo). `RodapeGlobal` e `DialogoPercentuais` chamam `carregar_modulos()` ao serem criados.

## Falha crítica

Uma exceção em qualquer etapa fecha a tela de carregamento, grava a etapa e o traceback em `logs\erros.log` e mostra
"Não foi possível iniciar o AtivaLICITEI" com a etapa e o motivo. A conexão com o banco é fechada e o programa sai
com código 1. O banco só é alterado em transações (migrações com backup prévio) e as credenciais ficam no cofre.

## Interface

`tela_carregamento.py`: janela sem bordas, centralizada, 600 × 320 px lógicos multiplicados pela escala do Windows
(`winfo_fpixels("1i") / 96`, entre 1,0 e 3,0). Azul-marinho `#0B1B36`, destaque verde-petróleo `#19C2AE`, Segoe UI.
Marca oficial em PNG branco gerado do `assets/logo_original.png` em três tamanhos
(`assets/logo_carregamento.png`, `_150`, `_200`), escolhido pela escala; sem o arquivo, o nome é escrito em texto.
Em 1366 × 768 a 100 % ocupa 600 × 320; a 150 %, 900 × 480.
