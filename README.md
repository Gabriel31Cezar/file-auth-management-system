# File & Auth Management System

Aplicação web **full-stack** para autenticação segura de usuários e gerenciamento inteligente de arquivos. O sistema combina uma **API REST em FastAPI** com um painel web em **HTML, CSS e JavaScript puro**, organizando automaticamente os arquivos enviados por categoria e data, detectando duplicados via **SHA-256**, aplicando etiquetas por regras e gerando links temporários de compartilhamento.

## Funcionalidades

### Autenticação e Segurança
* Cadastro e login de usuários com senha criptografada.
* Autenticação via **JWT (Bearer Token)** para proteger as rotas privadas.
* Isolamento de arquivos por usuário no servidor e validação de caminho para evitar acesso indevido (*path traversal*).
* Limite de tamanho por upload (**50 MB**).

### Organização e Gestão de Arquivos
* Upload por **arrastar e soltar** (*drag & drop*) ou seleção múltipla.
* Categorização automática por extensão (Documentos, Apresentações, Planilhas, Imagens, Design e 3D, Vídeos, Áudio, Compactados, Bancos de dados, Código, Executáveis e Fontes).
* **Detecção de duplicados por conteúdo (SHA-256):** mesmo que um arquivo seja enviado com outro nome, o sistema identifica que é duplicado.
* **Pré-visualização integrada** em modal (imagens, PDFs, vídeos, áudios e arquivos de texto/JSON).
* Download, renomeação e exclusão permanente com atualização imediata do histórico.

### Etiquetas e Compartilhamento
* **Regras automáticas de etiquetas:** defina palavras-chave (ex.: `fatura` → `Financeiro`) para classificar arquivos no momento do upload.
* Edição manual de etiquetas por arquivo e filtros combinados (nome, categoria e etiqueta).
* **Links temporários de compartilhamento:** gere URLs públicas com prazo de expiração em horas e limite opcional de downloads, sem exigir login de quem recebe o link.

### Interface e Visualização
* Painel com estatísticas em tempo real (total de arquivos, espaço ocupado e categoria mais ativa).
* Gráfico interativo de distribuição por categoria com **Chart.js**.
* Suporte a **tema claro e escuro**.

## Tecnologias Utilizadas

* **Back-end:** Python, FastAPI, SQLAlchemy 2.0, Pydantic, SQLite
* **Front-end:** HTML5, CSS3, JavaScript (ES6+), Chart.js
* **Segurança:** JWT, hashing de senhas, SHA-256 para verificação de integridade/duplicidade

## Estrutura do Projeto

```text
file-auth-management-system/
├── backend/
│   ├── auth.py            # Rotas de cadastro, login e perfil
│   ├── config.py          # Configurações e variáveis de ambiente
│   ├── database.py        # Conexão e sessão do SQLite
│   ├── dependencies.py    # Validação do usuário autenticado via JWT
│   ├── files.py           # Upload, listagem, preview, tags, regras e links temporários
│   ├── main.py            # Inicialização do FastAPI e arquivos estáticos
│   ├── models.py          # Modelos SQLAlchemy (User, FileRecord, TagRule, ShareLink)
│   ├── organizer.py       # Motor de categorização automática por extensão/data
│   ├── schemas.py         # Schemas Pydantic de entrada e saída
│   └── security.py        # Funções de hash de senha e geração de token JWT
├── frontend/
│   ├── index.html         # Estrutura da tela de login, painel e modais
│   ├── style.css          # Estilos responsivos e suporte a tema claro/escuro
│   └── app.js             # Consumo da API, gráfico e interações da interface
├── requirements.txt
└── README.md
```

## Como Executar Localmente

1. **Clone o repositório e entre na pasta do projeto:**
   ```bash
   git clone https://github.com/Gabriel31Cezar/file-auth-management-system.git
   cd file-auth-management-system
   ```

2. **Crie e ative o ambiente virtual:**
   ```bash
   python -m venv .venv
   # Windows (PowerShell):
   .venv\Scripts\Activate.ps1
   # Linux/macOS:
   source .venv/bin/activate
   ```

3. **Instale as dependências:**
   ```bash
   pip install -r requirements.txt
   ```

4. **Inicie o servidor a partir da pasta `backend/`:**
   ```bash
   cd backend
   uvicorn main:app --reload
   ```

5. **Acesse no navegador:**
   * **Interface web:** `http://127.0.0.1:8000/app/`
   * **Documentação interativa da API (Swagger):** `http://127.0.0.1:8000/docs`

> *Nota:* se você já tinha um `backend/app.db` de uma versão anterior, apague o arquivo antes de iniciar o servidor para que o SQLite recrie as tabelas com os novos campos (`file_hash`, `tags`, `tag_rules` e `share_links`).

## Principais Endpoints da API

| Método     | Rota                        | Descrição                                                            |
|:-----------|:----------------------------|:---------------------------------------------------------------------|
| `POST`     | `/auth/register`            | Cria um novo usuário                                                 |
| `POST`     | `/auth/login`               | Autentica e retorna o token JWT                                      |
| `GET`      | `/auth/me`                  | Retorna os dados do usuário logado                                   |
| `POST`     | `/files/upload`             | Envia, categoriza, calcula SHA-256 e aplica regras de etiquetas      |
| `GET`      | `/files`                    | Lista o histórico (suporta filtros por `busca`, `categoria` e `tag`) |
| `GET`      | `/files/{file_id}/preview`  | Retorna o arquivo para visualização inline                           |
| `GET`      | `/files/{file_id}/download` | Faz o download do arquivo                                            |
| `PATCH`    | `/files/{file_id}`          | Renomeia o arquivo                                                   |
| `PATCH`    | `/files/{file_id}/tags`     | Atualiza as etiquetas manuais do arquivo                             |
| `DELETE`   | `/files/{file_id}`          | Exclui o arquivo e seus links associados                             |
| `GET/POST` | `/files/rules`              | Lista ou cria regras automáticas de etiquetas                        |
| `DELETE`   | `/files/rules/{rule_id}`    | Remove uma regra automática                                          |
| `POST`     | `/files/{file_id}/share`    | Gera um link temporário com expiração e limite de downloads          |
| `GET`      | `/files/shared/{token}`     | Download público via link temporário válido                          |