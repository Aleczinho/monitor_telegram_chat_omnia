# Omnia Monitor · Sapphire Glass

[Antes](sapphire/before.png) · [Escuro](sapphire/dark1440.png) · [Claro](sapphire/light1440.png) · [Menu compacto](sapphire/collapsed.png) · [Eventos no celular](sapphire/dark375events.png) · [Aparência](sapphire/appearance.png) · [Immersive Glass](sapphire/immersive.png)

As capturas usam 68 eventos simulados gravados em SQLite temporário por meio da fila do projeto. Os templates usam os dados das rotas existentes. A comparação mostra o painel anterior em 1366 px e o novo em 1440 px.

## Auditoria da versão local

- `app/static/dashboard/liquid.css:2` definia apenas o esquema escuro. Cores literais estavam espalhadas por botões, campos e barras.
- `app/static/dashboard/liquid.css:114` aplicava o mesmo destaque luminoso à navegação e aos controles. A faixa branca ocupava a altura do menu e atraía mais atenção que a seleção.
- `app/static/dashboard/dashboard.js:127` acompanhava o ponteiro em várias superfícies. A animação ambiente e os reflexos competiam com os indicadores.
- `app/templates/dashboard/base.html:28` usava um fundo fixo. Não havia seletor de tema nem importação de wallpaper nesta cópia. A chave de preferência do menu foi mantida.
- `app/templates/dashboard/events.html:16` exibia todos os filtros antes do primeiro resultado, mesmo no celular.

## Decisões

| Uso | Escuro | Claro |
| --- | --- | --- |
| Fundo | #0B0E14 | #EDF1F6 |
| Superfície | #141A24 | #FAFCFF |
| Elevação | #1C2431 | #FFFFFF |
| Ação com texto branco | #2861CE | #2864D8 |
| Série principal | #397BF5 | #2864D8 |
| Texto | #E8EDF5 | #172231 |
| Texto secundário | #A6B4C7 | #526176 |
| Sucesso | #36C98F | #08744E |
| Atenção | #E5B454 | #875200 |
| Crítico | #FF8591 | #B72340 |
| Informação | #83B5FF | #2059B7 |

A ação no escuro usa safira mais profunda para sustentar texto branco. A cor de cada estado acompanha um rótulo. A fonte do sistema evita downloads. Números tabulares e identificadores em monoespaçada ajudam a comparar registros.

O menu e o cabeçalho usam vidro estrutural com difusão. O conteúdo mantém pelo menos 92% de opacidade em navegadores compatíveis. Diálogos, dicas e seleções usam borda e sombra de contato. O fundo é estático e as superfícies têm preenchimento sólido quando falta suporte ao desfoque. As transições duram 130, 190 ou 280 ms.

Em **Aparência**, o padrão é Escuro com Subtle Glass. Pure oculta o fundo. Balanced, Immersive e Frosted variam intensidade e difusão. Ajustes manuais ativam o perfil personalizado. O botão Salvar grava a preferência na chave local `omnia:appearance:v1`. Esc cancela a prévia. Para remover uma imagem salva, use **Usar fundo original** e salve. A imagem fica no armazenamento local da mesma origem, sem sincronização entre dispositivos. Evite imagens sensíveis em perfis compartilhados. O limite de 1,5 MB reduz o custo de leitura. O modo reduzido dispensa filtros e movimento.

## Marca

[Prancha vetorial](sapphire-star.html) · [Comparação renderizada](sapphire/marks.png)

| Proposta | Leitura, escala e identidade |
| --- | --- |
| Sapphire Star | Curvas contínuas mantêm a silhueta em 16 px. O centro facetado diferencia a marca sem depender de animação. Escolhida para a interface. |
| Signal Star | Os arcos comunicam monitoramento diretamente. Em 16 px, o espaço entre os traços fica pequeno. |
| Crystal Star | As facetas reforçam o vidro em 48 a 128 px. A geometria tem menos definição em tamanhos menores. |

A prancha inclui 16, 24, 32, 48, 64 e 128 px. Os SVGs editáveis estão em `app/static/dashboard`. O menu usa `omnia.svg` a 34 px em ambos os modos. O favicon é simplificado. Há variantes `omnia-symbol`, `omnia-mono`, `omnia-light`, `omnia-dark` e `omnia-horizontal`, além de `signal.svg` e `crystal.svg`.

## Implementação por área

- **Estrutura** — `base.html`, `ui.html`, `liquid.css`, `dashboard.js`. Seleção discreta, ícones lineares, dicas por foco e ponteiro, busca por teclado, feedback de navegação e componentes de ação, formulário, lista e estado vazio.
- **Aparência** — `appearance.html`, `appearance.js`, `aurora.svg`. Tema do sistema, claro ou escuro. Prévia, mensagem de erro, confirmação e restauração.
- **Visão geral** — `overview.html`. Métricas com divisores, gráfico em cor sólida, grade discreta, períodos de 7 e 14 dias, distribuição e severidade sobre o histórico completo. Os períodos alteram apenas a atividade diária.
- **Eventos** — `events.html` e macros de `ui.html`. Filtros avançados recolhíveis no celular, abertos quando há valor selecionado. A ordem e a paginação do servidor foram mantidas.
- **Repositórios** — `repositories.html`. Fontes, estados e histórico em linhas compactas.
- **Notificações e detalhe** — estilos compartilhados para contagens, tentativas, falhas, mensagens e metadados. O detalhe empilha termos e valores em telas estreitas. Nenhuma mudança nos contratos, no envio ao Telegram ou nos webhooks.
- **Testes** — `tests/test_dashboard_ui.py` também verifica a entrega do script de aparência e o XML do favicon.

## Validação local

- As orientações de Taste Skill guiaram hierarquia e contenção visual. Web Design Guidelines orientou a revisão de formulários, teclado e movimento. O navegador integrado estava indisponível. Usei o Chromium do Playwright e axe-core temporário fora do projeto.
- 100 testes do pytest passaram. Houve um aviso de depreciação do TestClient do Starlette com httpx. Ruff check e format passaram em 47 arquivos. Os dois scripts passaram em node --check. Não há tarefa de verificação estática de tipos configurada.
- Build de wheel com pip concluído. Os 21 arquivos de templates e assets coincidem byte a byte com o pacote. Nenhuma dependência do projeto foi adicionada ou removida.
- Chromium sem rolagem horizontal em 320, 375, 768, 1024, 1280, 1440 e 1920 px, em cinco páginas e dois temas. Zoom CSS de 200% em 1280 px também sem transbordamento horizontal. Testes de teclado, menu, busca, períodos, perfis, imagem local, cancelamento, restauração, tema do sistema e efeitos reduzidos.
- axe-core sem violações detectadas nas verificações automáticas A e AA executadas nas cinco páginas e no diálogo de aparência em ambos os temas a 1280 px e na busca. A avaliação automática não certifica conformidade integral. Não houve validação manual com leitor de tela, Safari, Firefox ou hardware móvel de baixa potência.
- A mediana até DOMContentLoaded foi de aproximadamente 25 ms em 70 carregamentos locais de HTML pré-renderizado com recursos interceptados. A medição exclui servidor e rede de produção. O painel segue renderizado no servidor. Por isso, não foram introduzidos esqueletos artificiais, atualização em tempo real nem indicadores de saúde simulados.
