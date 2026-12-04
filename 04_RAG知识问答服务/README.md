# 项目四：RAG 知识问答服务（前后端连接）

把组织的知识资产（网页新闻、PDF 论文）存进向量数据库，提问时先检索、再让大模型基于检索结果回答。这次和之前学的 RAG 不同的地方是：**前端和后端直接连起来了**。

- 课程：亚洲大学《AI 程序》(IS143111)，2026-11-23 课堂作业（小组提交 2 张截图）
- 基础代码：课程实践资料 `ai-rag.zip`（后端）、`frontend.zip`（前端）。韩文原版前端保留为 `frontend/external_index_韩文原版.html`

## 1. 利益相关者、痛点与价值

| 利益相关者 | 痛点 | 这个 AI 服务提供的价值 |
| --- | --- | --- |
| 组织内的员工 | 资料散在网页新闻、PDF 报告里，找起来慢 | 用自然语言提问，直接得到基于资料的回答，并标出来源（Source 1、Source 2…） |
| 组织（知识资产的拥有者） | 通用大模型会编造，不了解内部资料 | 只根据检索到的内容回答，资料里没有就说找不到，不乱猜 |
| 说不同语言的使用者 | 原版界面和回答都是韩文 | 界面和回答改成中文（作业要求：改成中文或英文） |

## 2. 架构图

```mermaid
flowchart LR
    U[用户 / 浏览器] --> FE[前端控制台<br/>external_index.html :5174<br/>Vue 3]
    FE -->|POST /upload-topic| BE[RAG 后端 FastAPI :8001]
    FE -->|POST /upload-paper| BE
    FE -->|POST /rag-query| BE
    BE -->|新闻搜索| NV[Naver 搜索 API]
    BE -->|向量化 Embedding| OE[OpenAI Embeddings]
    BE <-->|存取向量| VS[(FAISS 向量库<br/>web / pdf 两个)]
    BE -->|基于检索结果生成回答| LLM[OpenAI gpt-4o]
```

## 3. 构成图

```mermaid
flowchart TB
    subgraph 前端
        F1[网页主题上传]
        F2[PDF 上传]
        F3[问答：选来源 web / pdf + top_k]
    end
    subgraph 后端 FastAPI
        B1[upload-topic：搜索 → 切块 → 向量化 → 保存]
        B2[upload-paper：PDF 取文字 → 切块 → 向量化 → 保存]
        B3[rag-query：检索 top_k → 拼上下文 → 大模型回答]
    end
    subgraph 数据
        D1[(faiss_db/web)]
        D2[(faiss_db/pdf)]
    end
    subgraph 外部 AI
        A1[OpenAI Embeddings]
        A2[OpenAI gpt-4o]
        A3[Naver 新闻搜索]
    end
    F1 --> B1 --> D1
    F2 --> B2 --> D2
    F3 --> B3
    B3 --> D1 & D2
    B1 --> A3 & A1
    B2 --> A1
    B3 --> A2
```

## 4. API 契约（请求 → 响应）

| 端点 | 请求 | 响应 |
| --- | --- | --- |
| `POST /upload-topic?topic=…` | 查询参数 `topic` | `{"message", "collected", "sample_titles"}` |
| `POST /upload-paper` | 表单文件 `file`（只接受 .pdf） | `{"message", "extracted_characters", "preview"}`；不是 PDF → 400；扫描版取不出文字 → 422 |
| `POST /rag-query` | JSON `{"prompt": str, "source": "web" \| "pdf", "top_k": int ≥ 1}` | `{"prompt": str, "response": str}`；来源不对或向量库没加载 → 400 |

## 我做了什么

1. 为后端建虚拟环境、装依赖，配置 `.env`（OpenAI Key、连接 MariaDB 的地址），在 8001 端口启动。
2. **把回答改成中文**：后端提示词里有两处要求“用韩文回答”（PDF 问答、网页问答各一处），改成“用简体中文回答”。
3. **把前端改成中文**：标题、按钮、说明、提示文字全部翻译成中文。
4. **修复前后端契约不一致**：前端读取回答字段 `answer`，后端实际返回 `response`，导致页面显示整段原始 JSON，长句还被截断。让前端也读取 `response`，并让长文本自动换行。
5. 验证两种来源：
   - 网页来源：“半导体股票最近有什么动态？” → 中文回答，并标注 Source 2、Source 4
   - PDF 来源（论文《Attention Is All You Need》）：“attention 是什么？” → 中文解释注意力机制

## 遇到的问题和解决

| 问题 | 原因 | 解决 |
| --- | --- | --- |
| 不管用什么语言提问都用韩文回答 | 提示词里写死了 “Answer in Korean” | 改成 “Answer in Simplified Chinese” |
| 页面显示原始 JSON、回答被截断 | 前端读 `answer`，后端返回 `response`（边界上的契约没对齐） | 前端兼容 `response` 字段，长文本换行 |
| 没有 Naver API 密钥 | 网页搜索要 Naver 开发者账号 | 网页来源用课程资料里已经建好的新闻向量库演示；要重新搜索需申请密钥，或换成课上学过的 Google API |

## 运行方法

```bash
# 后端（8001）
cd backend
py -3.11 -m venv venv311
venv311\Scripts\activate
pip install -r requirements-e.txt
copy .env.example .env      # 填入 OpenAI Key 等
python -m uvicorn rag_external-web_pdf_closed_llm:app --port 8001

# 前端（5174）
cd frontend
python -m http.server 5174
```

浏览器打开 `http://localhost:5174/external_index.html`。向量库数据（`faiss_db/`）没有放进来：先在页面上用“网页主题上传”或“PDF 上传”建立向量库，再提问。

## 截图

`作业截图/`：网页来源问答一张、PDF 来源问答一张（界面和回答都是中文）。

## 下一步（期末项目可以做的扩展）

- 这个 RAG 服务**还没有接入 Java 认证服务器**（老师说“留了余地，大家以后可以连接”）：可以像项目三那样，加上 JWT 校验，只让登录用户提问。
