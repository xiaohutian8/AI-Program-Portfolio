# AI 程序课程作品集

亚洲大学《AI 程序》(IS143111) 2026 年秋季学期的实践项目，指导教授：林圣烈博士。

## 按老师的要求整理

老师对期末作业和作品集反复强调的几点，每个项目的 README 都按这个顺序写：

| 老师的要求 | 在 README 里对应 |
| --- | --- |
| 明确给**哪些利益相关者**、解决什么**痛点**、提供什么**价值** | 第 1 节 利益相关者、痛点与价值 |
| 能用**架构图和构成图**呈现 | 第 2 节 架构图、第 3 节 构成图（Mermaid，GitHub 上会直接画出来） |
| **连接**是第二重要的：设计请求与响应的**契约**，划清服务**边界** | 第 4 节 契约 |
| 代码可以交给 AI，但必须能**验证 AI 做出的结果** | “我做了什么”里的验证步骤、“遇到的问题和解决” |
| 用老师给的代码模板，按小组企划去改，重视**协作** | “待补充”：小组分工、改动内容 |

期末作业评分：**商业价值 50 分、架构 30 分、项目协作过程 20 分**。

## 四个项目

| 项目 | 利益相关者与价值 | 核心技术 | 结果 |
| --- | --- | --- | --- |
| [01 LangChain 统一 AI 助手](01_LangChain统一AI助手/README.md) | 顾客随时得到答案；客服不再被重复咨询淹没，紧急咨询自动升级给人工 | LangChain、OpenAI、RAG、Agent、Gradio | 8 个模式全部跑通；统一助手能回答 FAQ、联网查天气 |
| [02 FastAPI 模型服务](02_FastAPI模型服务/README.md) | 把模型做成别人能调用的 API（练习，为期末项目打基础） | FastAPI、Pydantic、Uvicorn、Swagger UI | 7 个练习全部启动并通过接口测试 |
| [03 AI 语音翻译服务](03_AI语音翻译服务/README.md)（期末项目底座） | 语言不通的人直接说话就能翻译；运营方只让登录用户调用收费的大模型 | FastAPI、Whisper、OpenAI、Java 17、JWT、bcrypt、MariaDB、Docker | 注册 → 登录 → 令牌 → 翻译全链路跑通；无令牌返回 401 |
| [04 RAG 知识问答服务](04_RAG知识问答服务/README.md) | 员工用自然语言查组织资料（新闻、PDF），回答有出处、不乱编 | FastAPI、FAISS、OpenAI Embeddings、gpt-4o、Vue 3 | 界面和回答改成中文；修复前后端字段不一致；网页、PDF 两种来源都能问答 |

## 整体技术地图

```mermaid
flowchart LR
    subgraph 前端
        G[Gradio]
        H[HTML 页面]
    end
    subgraph 后端
        FA[FastAPI 模型服务]
        JV[Java 认证服务器]
    end
    subgraph AI
        LC[LangChain Agent / RAG]
        WH[Whisper 语音识别]
        OA[OpenAI 大模型]
    end
    subgraph 数据与部署
        DB[(MariaDB)]
        VD[(Chroma 向量库)]
        DK[Docker]
    end
    G --> LC --> OA
    LC --> VD
    H --> JV --> DB
    H --> FA --> WH
    FA --> OA
    DB -.-> DK
```

老师说这门课已经覆盖了 AI 服务需要的全部核心要素：**FastAPI**（模型服务）+ **Java**（认证、服务之间的契约连接）+ **RAG**。

## 文件夹结构

```
AI程序作品集/
├── 01_LangChain统一AI助手/   代码 + 作业截图/（10 张运行截图）
├── 02_FastAPI模型服务/       7 个练习的代码
├── 03_AI语音翻译服务/        auth-server/（Java）+ voice-ai/（Python）+ mariadb/（Docker）
├── 04_RAG知识问答服务/       backend/（FastAPI）+ frontend/（Vue）+ 作业截图/
└── 课堂笔记/                 11/09、11/23 课堂内容整理
```

## 说明

- 四个项目的基础代码来自课程实践资料。每个项目的“我做了什么”和“遇到的问题和解决”是我自己的部分。
- 环境搭建、排错和文档整理时使用了 AI 编程助手（Claude），并逐项验证了结果，这正是老师强调的“给 AI 安排工作、验证 AI 的结果”。
- API Key、密码等敏感信息都没有放进来，用 `.env.example` 代替，运行前复制成 `.env` 填入自己的值。

## 待补充（期末项目完成后）

- [ ] 期末项目：小组企划、目标利益相关者和痛点、我负责的部分、在底座上做的改动
- [ ] 期末项目的架构图、构成图、演示截图或录屏
- [ ] 期末发表后，请老师帮忙看作品集（老师说愿意的话可以帮每个人看）
