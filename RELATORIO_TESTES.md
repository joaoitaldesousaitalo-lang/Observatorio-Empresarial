# Relatório de testes · JUCEPI 1.0.0 · 17/12/2026

Windows, Python 3.15.3, SQLite, Flask e Microsoft Edge via Playwright em modo headless. Bases temporárias para alterações, falhas e autenticação. Inspeção visual de capturas do painel, sem sessão manual completa com operador.

**Contagem** — 57 casos unittest em 21,075 s e oito roteiros de navegador. Total de 65 unidades executadas, 65 aprovadas e zero reprovadas na rodada consolidada. Cada roteiro conta uma vez, independentemente do número de verificações internas. Repetições, inspeções e conferências operacionais ficam fora dessa soma. Quatro avaliações complementares pendentes.

## Matriz de execução

Os IDs U agrupam os métodos test_* dos arquivos indicados. Os IDs N correspondem aos scripts verificar_*.py.

| ID | Módulo | Cenário | Esperado | Obtido | Status |
|---|---|---|---|---|---|
| U01 | test_acesso | Login, perfis, CSRF, bloqueio, senha, expiração e migração | Negar chamadas indevidas e preservar último administrador | 8/8, APIs anônimas recusadas e perfis restritos | Aprovado |
| U02 | test_app | Painel, filtros, repetição e base indisponível | Totais consistentes, reversão e 503 sem criar base | 6/6, inclusive base vazia e ausente | Aprovado |
| U03 | test_comparativos | Períodos, base zero e importação | Comparação válida ou ausência sinalizada | 5/5 | Aprovado |
| U04 | test_entrega | Versão, painel, cópia, cache, sessão, prévia e escape | Preservar equivalência, privacidade e conteúdo textual | 7/7, inclusive recusa de sobrescrita | Aprovado |
| U05 | test_estrategia | Estoque, virada de ano, empates, lacunas e importação | Separar fluxo de estoque e atualizar indicadores | 7/7 | Aprovado |
| U06 | test_importacoes | Modelo, CSV, formatos inválidos, cancelamento, concorrência e rollback | Validar antes de gravar e rejeitar inconsistências | 8/8, histórico e totais conferidos | Aprovado |
| U07 | test_mapa | Malha, associação, filtros e atualização | Preservar 224 territórios e distinguir ausência | 5/5 | Aprovado |
| U08 | test_perfil | Rotas, cálculos, zero e cobertura parcial | Refletir os dados disponíveis | 3/3 | Aprovado |
| U09 | test_ranking | Empates, evolução, cobertura e filtros | Ordenação e recorte consistentes | 4/4 | Aprovado |
| U10 | test_relatorios | Formatos, validação, falha e texto | Gerar documentos e tratar entradas inválidas | 4/4 | Aprovado |
| N01 | acesso | Login, cadastro, troca e saída | Completar ciclo com senha temporária | Script terminou sem erro | Aprovado |
| N02 | perfil | Navegação e detalhe | Exibir o município escolhido | Script terminou sem erro | Aprovado |
| N03 | ranking | Seleção e integração com mapa | Abrir cidade correspondente | Script terminou sem erro | Aprovado |
| N04 | mapa | Seleção e expansão | Exibir ficha, legenda e fechar modal | Script terminou sem erro | Aprovado |
| N05 | visual | Filtros, saldo negativo, lacunas, apresentação e PNG | Sete cartões, tabelas e exportação | Sete PNG de 2400 × 1400 e retorno de foco verificados | Aprovado |
| N06 | comparativos | Períodos e navegação | Renderizar tabela e comparação | Script terminou sem erro | Aprovado |
| N07 | relatorios | Sete modelos, prévias e downloads | Documentos legíveis e downloads nos três formatos | PDF, XLSX e CSV verificados por código | Aprovado |
| N08 | entrega | Menu, cache, falha de rede e sessão vencida | Recuperar painel, evitar repetição e exigir login | Uma consulta por filtro, uma malha e retorno ao login | Aprovado |
| P01 | Compatibilidade | Firefox, Safari e celulares físicos | Fluxos equivalentes ao Edge | Sem execução nesses ambientes | Não executado |
| P02 | Acessibilidade | Leitor de tela e validação por usuários | Uso autônomo de todos os módulos | Sem avaliação assistiva completa | Não executado |
| P03 | Capacidade | Carga concorrente em escala institucional | Medir latência, bloqueios e limites | Sem ensaio de carga | Não executado |
| P04 | Segurança | Avaliação independente e revisão operacional | Identificar riscos além da suíte | Sem auditoria independente | Não executado |

## Evidências adicionais

- Base local antes da entrega com dez tabelas, integridade OK, sem violações de chaves estrangeiras, duplicatas mensais ou diferenças entre variação de estoque e saldo nas transições disponíveis. Foram encontrados 1.440 registros, 12 municípios, cinco setores, três entradas de importação, uma de relatório e 15 de auditoria. Conta administrativa ativa com hash Argon2id. Índices de unicidade, período e setor conferidos.
- Em 2026, 25.742 aberturas menos 11.057 baixas resultam em saldo de 14.685. Estoque final de 157.208 na amostra. Cópia verificada em database/backups e restauração separada validada. Sem troca da base ativa.
- N08 em uma execução local, do clique até o seletor visível, em milissegundos. Entrada e painel 981, indicadores 83, análise visual 138, mapa 200, ranking 184 e comparativos 121. Retorno aos indicadores 73 e ao mapa 77. Medida pontual com automação, sem garantia sobre tempo de pintura completa ou carga concorrente.
- Conferência de capturas do painel a 360 e 1440 px. A transição lateral cobria parte da tela durante o redimensionamento. Removida a transição, N08 repetido com abertura e Escape. As demais suítes de navegador foram executadas antes desse ajuste de CSS.
- A primeira tentativa de instalação offline encontrou cache incompleto. Após baixar dependências em ambiente temporário, a instalação do ZIP foi repetida com cache local. Foram instalados 18 pacotes, carregadas 1.440 linhas e executados migração, criação de administrador temporário via CLI, autenticação, consulta e iniciar.bat --verificar. O ZIP não contém a base local. No servidor local iniciado pelo BAT, GET /login retornou 200, GET / retornou 302 e GET /api/dashboard sem sessão retornou 401.

Em uma repetição adicional da instalação isolada, migrar-acesso retornou código 1. O diagnóstico completo não foi retido. Nova instalação em outra pasta concluiu a mesma sequência. A causa da ocorrência permanece aberta, fora dos 65 testes. Se ocorrer novamente, preserve a mensagem completa, confira a pasta e o backup e não substitua a base ativa.

## Correções e reprodução

O painel disparava quatro chamadas. Agora usa /api/dashboard e preserva as rotas anteriores. Ajustados estados de falha, navegação durante consultas, reuso de indicadores, revalidação da malha, retorno a credencial temporária e expiração ao ampliar limites. Removidos caminhos antigos de administração e relatório. Unificada a porta local em 5006.

Execute na raiz em ambiente de teste. Os pacotes opcionais abaixo servem aos roteiros com Edge instalado. Os scripts de verificação podem criar capturas e documentos demonstrativos no diretório temporário.

```powershell
.\.venv\Scripts\python.exe -m unittest -v
uv pip install --python .venv/Scripts/python.exe playwright pymupdf pypdf
Get-ChildItem verificar_*.py | ForEach-Object {
    .\.venv\Scripts\python.exe $_.FullName
    if ($LASTEXITCODE -ne 0) { throw $_.Name }
}
```

Os resultados são uma síntese da execução local. Os scripts permanecem no pacote para reprodução. Não foram incluídos logs privados, bases de teste ou capturas de contas. O resultado não certifica segurança nem homologa uso em produção.
