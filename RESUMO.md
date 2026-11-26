# DevilFx Orçamentos — resumo do projeto (26/11/2026)

Aplicação local para macOS (Python 3.12 + PySide6) usada pela DevilFX para fazer orçamentos de efeitos especiais para eventos. A versão em uso é a 1.2.1; a versão 1.3.1 está pronta mas ainda não foi construída nem instalada.

## Onde está cada coisa

| O quê | Onde |
|---|---|
| Projeto (pasta atual, indicada pelo João) | `/Users/joaofonseca/Desktop/DevilFx/IT` |
| Versão nova 1.3.1 | subpasta `v1.3/` do projeto |
| App instalada (1.2.1) | `/Applications/DevilFx Orçamentos.app` |
| Dados reais | `~/Library/Application Support/DevilFx Orçamentos/dados/devilfx_orcamentos.sqlite3` |
| Cópias de segurança | `~/Library/Application Support/DevilFx Orçamentos/backups/` |

Nota: até 26/11 o projeto estava em `~/Desktop/IT Projects/devilfx-orcamentos`. A estrutura exata dentro da pasta nova não foi verificada. Não existe repositório Git da app (o repositório `joaofonseca1296/DevilFX` no GitHub é o site da empresa).

## Estado

- **Feito:** versão 1.3.1 escrita e testada (29 testes automáticos sobre uma cópia da base de dados real). A experiência sobre uma cópia dos dados correu no Mac sem erros (15/11).
- **Por fazer:** construir a `.app` em macOS e instalá-la. Faz-se com duplo clique em `v1.3/2 - Construir e instalar.command`. A construção só foi testada em Linux.
- Se os scripts falharem depois de mover a pasta, apagar `v1.3/.venv` e voltar a correr (o ambiente Python é recriado).

## Como usar a pasta `v1.3`

1. `1 - Experimentar (sobre uma cópia).command` — abre a versão nova sobre uma cópia dos dados; não toca na app instalada nem nos dados reais.
2. `2 - Construir e instalar.command` — constrói a `.app`, testa-a e, depois de confirmar, instala em `/Applications`. A versão anterior fica guardada com «(anterior …)» no nome.

Requer Python 3.12 (`brew install python@3.12`).

## O que a 1.3.1 acrescenta à 1.2.1

- **Início:** próximos eventos, orçamentos por estado e lista do que precisa de atenção (equipamento em falta, consumíveis a comprar, orçamentos enviados sem resposta).
- **Distribuição por dias, palcos e artistas:** grelha artigo × artista. Escreve-se a quantidade em cada célula; avisa quando passa o orçamentado ou o stock livre nesse dia.
- **PDF «Listagem por artista»:** capa, faixa vermelha por palco, nome do artista em destaque, um cartão por efeito (máquina + consumíveis) e resumo por dia. Opção de uma folha por artista ou programa corrido por dia.
- **Stock:** disponibilidade de equipamento por datas com conflitos entre eventos; registo de manutenções e avarias; consumíveis com entradas, saídas, acertos, stock mínimo e saída por evento.
- **Clientes:** ficha com contactos, totais e histórico de orçamentos.

## Regras de negócio decididas

- **Consumível associado a uma máquina** (Stock → Consumíveis → «Associar a máquina…»): aparece no cartão dessa máquina, logo a seguir a ela. Ao escrever a quantidade da máquina na grelha, o consumível recebe a mesma quantidade se a célula estiver vazia.
- **Título do cartão** = «Nome do efeito» da máquina (ex.: FIRE MACHINE, CO2 JET, STADIUM SHOT); sem nome, usa a categoria.
- **Contagem de máquinas:** dentro do mesmo palco reutilizam-se entre artistas (conta o máximo); entre palcos do mesmo dia somam (assume-se que funcionam em simultâneo). Consumíveis somam sempre.
- **Reservas de equipamento:** contam os orçamentos em Rascunho, Enviado e Aprovado, nas datas do evento. Recusados e cancelados não contam.

## Limitações e suposições a confirmar

- **O código-fonte da 1.2.1 perdeu-se.** A 1.3 reutiliza os módulos compilados da app instalada (`v1.3/legacy/`, só funcionam em Python 3.12) e acrescenta código novo em `v1.3/devilfx/`. O editor de orçamentos, o catálogo, os cronogramas clássicos, o PDF do orçamento e as configurações são os originais e não podem ser alterados por dentro.
- **Stock inicial dos equipamentos:** lido do campo «unidade» do catálogo quando tinha só um número (FLAMEBLAZER 8, STADIUMSHOT III 4, Powershot 4, consola e DMX 1). ECO2JET, Sparkular e LowFog ficaram «por definir». Falta confirmar.
- **Stock de consumíveis começa a zero:** é preciso registar as entradas.
- **Fonte do PDF:** o nome do artista usa a Arial Black do macOS; ainda não foi vista em uso.

## Dados

A 1.3 usa a mesma base de dados. No primeiro arranque faz uma cópia de segurança e só depois acrescenta tabelas e colunas; nada é alterado nem apagado, e a 1.2.1 continua a abrir a base migrada.

Tabelas novas: `stock_indisponivel`, `stock_movimentos`, `dist_planos`, `dist_artistas`, `dist_linhas`, `dist_valores`. Colunas novas: `equipment.stock_total`, `equipment.grupo_efeito`, `consumables.stock_minimo`, `consumables.equipment_id`.

Conteúdo em 15/11: 4 clientes, 9 equipamentos, 15 consumíveis, 8 orçamentos (90 linhas), 3 cronogramas.

## Melhorias sugeridas, ainda não feitas

1. Kits por efeito (máquina + consumíveis + acessórios adicionados ao orçamento de uma vez).
2. Folha de carga por dia, com conferência de saída e de regresso.
3. Registo de subaluguer quando falta equipamento.
4. Ficha de segurança por evento (distâncias, avaliação de risco).
5. Rácio de consumível por disparo, em vez de copiar a quantidade da máquina.
6. Equipa por evento (técnicos por dia e palco).
