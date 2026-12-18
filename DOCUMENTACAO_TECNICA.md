# Documentação técnica · 1.0.0

## Arquitetura e finalidade

O Observatório organiza a consulta local de indicadores empresariais demonstrativos do Piauí. O navegador recebe HTML Jinja e consulta APIs Flask da mesma origem. Os módulos Python validam filtros e calculam agregados no SQLite. As páginas usam recursos locais, sem servidor externo de mapas.

| Local | Responsabilidade |
|---|---|
| app.py, banco.py, importar.py | Registrar rotas, conectar ao SQLite e carregar dados/empresas.json |
| estrategia.py, comparativos.py, ranking.py, perfil.py, mapa.py | Consultas e regras analíticas |
| importacoes.py, planilha.py | Leitura, prévia e confirmação de lotes |
| relatorios.py, exportar.py | Preparação e geração de documentos |
| acesso.py, templates, static | Autorização, páginas, estilos, gráficos, navegação e geometria |
| iniciar.bat, iniciar.py, backup.py | Inicialização, verificação e recuperação local |
| database | Base e cópias privadas criadas na instalação |

Python ≥ 3.11 e SQLite ≥ 3.37 com tabelas STRICT. requirements.txt fixa Flask 3.1.3, Flask-Login 0.6.3, argon2-cffi 25.1.0, openpyxl 3.1.5, defusedxml 0.7.1 e ReportLab 5.1.3. Chart.js 4.4.9 e Leaflet 1.9.4 acompanham o frontend. Veja [instalação](README.md).

## Dados e cálculos

- municipios e setores têm chave id e nome único. Cada um se relaciona com muitas linhas de movimentacao_empresarial por municipio_id e setor_id. A combinação município, setor, ano e mês é única. Há índices adicionais de período e setor. Os IDs internos diferem do código IBGE.
- historico_importacoes registra lotes, resultado e contagens. historico_relatorios é criado sob demanda e registra metadados das gerações. O arquivo baixado fica com o usuário.
- usuarios identifica contas e perfis. sessoes referencia usuarios e armazena a chave derivada, início e atividade. auditoria_atividades referencia autor e alvo quando disponíveis. configuracao_acesso contém limites globais. tentativas_acesso controla falhas por chave de origem e conta.
- Aberturas e baixas são somas no intervalo. Saldo é a diferença entre elas e pode ser negativo. O painel agrega o último estoque disponível por município e setor dentro do filtro. Somar os estoques de todos os meses contaria empresas repetidamente. Municípios abrangidos conta IDs distintos com registros.
- A variação de aberturas do painel divide a diferença pelo total do período equivalente anterior e exibe o resultado em percentual. Exige a mesma cobertura de município, setor e mês e denominador diferente de zero. Participação divide a parcela pelo total do recorte. Nas séries, confira o mês de referência e as lacunas. Ranking e comparação usam o critério selecionado e sinalizam cobertura incompleta conforme o módulo.
- A [malha municipal do IBGE de 2024](https://geoftp.ibge.gov.br/organizacao_do_territorio/malhas_territoriais/malhas_municipais/municipio_2024/UFs/PI/PI_Municipios_2024.zip) é preparada por preparar_malha.py com pyshp, pyproj e shapely, opcionais. A geometria simplificada em WGS84 está em static/geojson. O código identifica o território e os nomes associam a amostra à malha. Os 224 polígonos não implicam cobertura empresarial estadual.

## Superfície HTTP

Consulte a lista exata com `.\.venv\Scripts\python.exe -m flask --app app routes`. Os caminhos agrupados abaixo compartilham o prefixo da primeira coluna.

| Prefixo | GET | POST |
|---|---|---|
| / | página inicial, login, conta, admin, municipio/‹codigo› | login, logout, conta |
| /api/ | health, dashboard, empresas, indicadores, evolucao, ranking, setores | — |
| /api/ | filtros/opcoes, indicadores/estrategicos, analise-visual, comparativos, ranking/empresarial, municipios/‹codigo›/perfil | — |
| /api/mapa/ | municipios, indicadores, municipio/‹codigo› | — |
| /api/importacoes/ | modelo, historico | validar, confirmar, cancelar |
| /api/relatorios/ | preview, historico | gerar/‹formato› |
| /api/admin/ | usuarios, auditoria | — |
| /admin/ | — | usuarios, usuarios/‹id›, usuarios/‹id›/redefinir, configuracoes |

Exemplo autenticado `GET /api/dashboard?ano=2026&mes=1`. Sem mês, o painel usa o ano. Uma requisição entrega indicadores, evolução, ranking e setores. As rotas individuais continuam disponíveis. A interface aborta consultas superadas, reaproveita a malha e invalida indicadores após importação. A malha aceita revalidação privada por ETag. Recarregue outras abas após alterações.

## Controles e limites

- A aplicação exige sessão por padrão. Login e recursos públicos necessários à entrada são exceções. A API retorna 401 sem sessão e 403 por falta de permissão ou CSRF inválido. Consulta usa análises. Gestor também gera relatórios e vê histórico de importações. Administrador importa, gerencia contas e consulta auditoria.
- Argon2id protege senhas. O servidor verifica atividade, validade, perfil e bloqueios por tentativas. Cookies HttpOnly e SameSite=Lax, tokens CSRF em formulários ou X-CSRF-Token, política de conteúdo e escape de texto reduzem exposição. Valores de filtros são vinculados às consultas e critérios dinâmicos devem permanecer restritos às opções conhecidas. Não registre corpo de login, cookies, senhas nem tokens.
- A sessão padrão dura até 30 minutos inativa ou oito horas totais. Sem JUCEPI_SECRET_KEY a chave é gerada por processo. Reiniciar pode exigir novo login. Consulte [configuração de acesso](ACESSO.md).
- Planilhas passam por limites de tamanho, estrutura e linhas, validação e confirmação transacional. Prévias são temporárias e vinculadas à sessão. Relatórios exigem revisão correspondente no cabeçalho X-Previa. O servidor verifica parâmetros e aplica tratamento de texto nas exportações. O intervalo é de até 120 meses, com um mês no mensal e ano civil completo no anual.

## Backup e recuperação

No PowerShell da instalação configurada, execute o primeiro comando. Para testar a recuperação, informe o caminho exato da cópia gerada e um destino **inexistente**.

```powershell
.\.venv\Scripts\python.exe backup.py
$origem = Read-Host "Caminho completo do backup verificado"
.\.venv\Scripts\python.exe backup.py --restaurar $origem --destino .\database\recuperado.db
```

A API de backup do SQLite copia uma leitura consistente. O utilitário verifica integridade, chaves estrangeiras, duplicatas e conteúdo lógico, recusa sobrescrita e invalida sessões e credenciais temporárias na restauração. Descarte como fonte qualquer arquivo cuja verificação falhe. Teste o recuperado em instalação separada, com o nome database/observatorio.db em pasta nova. Confira contagens, contas e histórico. A troca da base ativa requer autorização, parada da aplicação e preservação da original. Proteja as cópias com permissões do Windows, armazenamento cifrado e política de retenção.

## Riscos remanescentes

Servidor Flask de desenvolvimento, HTTP em loopback, SQLite local, prévias em memória e auditoria no mesmo banco. Quem controla a máquina pode acessar arquivos, alterar a auditoria ou copiar hashes. Verifique permissões e sincronização do OneDrive. O ZIP exclui a base, segredos e backups. Antes de uso institucional, exigir homologação de dados, avaliação de privacidade e segurança independente, revisão de dependências, teste de carga, TLS e plano operacional de recuperação.
