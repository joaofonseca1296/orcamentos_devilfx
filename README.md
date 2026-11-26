# DevilFx Orçamentos 1.3.1

Versão 1.3 da aplicação de orçamentos, com stock, distribuição por dias e
artistas, painel inicial e ficha de cliente.

## Como usar (macOS)

1. **`1 - Experimentar (sobre uma cópia).command`** — abre a 1.3 sobre uma
   cópia dos dados. Serve para ver tudo sem risco.
2. **`2 - Construir e instalar.command`** — constrói a `.app`, testa-a e,
   depois de confirmar, instala-a em `/Applications`. A versão anterior fica
   em `/Applications` com «(anterior …)» no nome.

Requer Python 3.12 (`brew install python@3.12`).

## Dados

Mesma base de dados da 1.2.1
(`~/Library/Application Support/DevilFx Orçamentos/dados/`). No primeiro
arranque a 1.3 cria uma cópia em `backups/devilfx_backup_antes_v1.3_*.sqlite3`
e só depois **acrescenta** tabelas e colunas — nada é alterado nem apagado:

| Novo | Para quê |
|---|---|
| `equipment.stock_total`, `equipment.grupo_efeito` | unidades em armazém; grupo na folha do artista |
| `consumables.stock_minimo`, `consumables.equipment_id` | alerta de stock mínimo; máquina a que o consumível está associado |
| `stock_indisponivel` | manutenções e avarias |
| `stock_movimentos` | entradas, saídas e acertos de consumíveis |
| `dist_planos`, `dist_artistas`, `dist_linhas`, `dist_valores` | distribuição por dias, palcos e artistas |

O stock inicial de cada equipamento foi lido do campo «unidade» quando este
tinha só um número (era aí que estava anotado na 1.2.1).

Voltar à 1.2.1 é possível: a versão antiga ignora as tabelas e colunas novas.

## Estrutura

- `legacy/app/` — módulos da 1.2.1, **compilados** (o código-fonte perdeu-se).
  Orçamentos, catálogo, cronogramas clássicos, PDF do orçamento e
  configurações continuam a ser estes, sem alterações.
- `devilfx/` — código novo (fonte): `bd.py` (migração), `stock.py`,
  `distribuicao.py`, `pdf_listagem.py`, `resumo.py`, `ui/`.
- `tests/` — `python -m pytest tests` (precisa de `tests/dados_exemplo.sqlite3`,
  uma cópia da base de dados).

Limitação: como `legacy/` está compilado para Python 3.12, a aplicação tem de
correr nessa versão, e os ecrãs originais não podem ser alterados por dentro.
