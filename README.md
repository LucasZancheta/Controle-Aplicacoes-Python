# 📦 Gerenciador de Aplicações Python  

## *(Versão Tkinter + ttkbootstrap)*

Uma aplicação desktop moderna desenvolvida em **Python**, utilizando **Tkinter** e **ttkbootstrap**, com o objetivo de facilitar o gerenciamento de múltiplas aplicações Python que precisam rodar simultaneamente — cada uma com seu próprio ambiente virtual (`.venv`) e arquivo principal (`app.py`).

A ferramenta elimina a necessidade de abrir várias janelas de CMD, oferecendo **um local único** para iniciar, parar, monitorar e observar logs de todas as aplicações.

---

## 🚀 Funcionalidades Principais

### ✔️ Gerenciamento centralizado de aplicações

- Cadastre ilimitadas aplicações Python.
- Cada aplicação possui:
  - **Nome da aplicação**
  - **Diretório do projeto**
  - **Caminho do Python do venv**
  - **Caminho do script principal**
- Os dados são armazenados automaticamente no arquivo `apps_config.json`.

---

## ▶️ Controle de execução das aplicações

A interface principal permite:

- **Iniciar uma aplicação**
- **Parar uma aplicação**
- **Reiniciar**
- **Monitorar o status em tempo real**
- **Exibir PID do processo**
- **Visualizar uptime**
- **Ver tempo total rodado**
- **Visualizar último início**
- **Mostrar início atual da execução**

---

## 📊 Tabela moderna com atualização automática

Na parte superior da tela principal existe uma tabela totalmente dinâmica que exibe:

| Coluna | Descrição |
|--------|-----------|
| Nome | Nome da aplicação |
| Status | Rodando / Parado |
| PID | PID do processo atual |
| Início atual | Data/hora em que o processo foi iniciado |
| Último início | Última vez que a aplicação foi executada |
| Tempo em execução | Tempo decorrido desde o início |
| Tempo total rodado | Tempo acumulado em execuções anteriores |

A cada ~300ms a tabela é atualizada automaticamente.

Linhas possuem cores distintas:

- **Verde** → Aplicação rodando
- **Vermelho** → Aplicação parada  

---

## 📜 Visualização e gerenciamento de logs

A parte inferior da tela exibe os logs da aplicação selecionada:

- Logs são capturados em tempo real.
- Logs de stdout e stderr são combinados.
- O histórico de logs é preservado durante a execução.
- Botão dedicado para **limpar logs da aplicação selecionada**.

---

## 🛠️ Tela de cadastro de aplicações (Admin View)

Através de um painel dedicado é possível:

- **Adicionar novas aplicações**
- **Editar aplicações existentes**
- **Remover aplicações**
- Visualizar diretórios e caminhos utilizados
- Abrir o arquivo `apps_config.json` para inspeção

Tudo isso através de uma tabela clara e organizada.

### A interface inclui

- Botões estilizados em **sucesso**, **aviso**, **perigo**, **info**.
- Visualização em tabela com:
  - Nome
  - Diretório do projeto
  - Caminhos completos
  - Tempo total rodado
- Seletor de linha
- Janela de cadastro com validação de caminhos

---

## 💾 Armazenamento automático

Toda alteração é salva automaticamente em: apps_config.json
