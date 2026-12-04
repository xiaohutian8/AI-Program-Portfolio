# 项目一：LangChain 统一 AI 助手

把 8 个 LLM 应用模式分别跑通，再整合成一个用 Gradio 发布、带登录的统一助手。助手会自己判断：该查 FAQ，还是该联网搜索。

- 课程：亚洲大学《AI 程序》(IS143111)，2026-11-02 课堂作业（按小组提交运行截图）
- 基础代码：课程实践资料 `gen-dev.zip`

## 1. 利益相关者、痛点与价值

| 利益相关者 | 痛点 | 这个 AI 服务提供的价值 |
| --- | --- | --- |
| 顾客 | 简单问题（密码重置、配送查询）也要排队等客服 | 随时得到答案；助手自己判断该查 FAQ、查内部文档还是联网 |
| 客服人员 | 大量重复咨询；紧急问题、差评混在里面容易漏掉 | 紧急咨询（urgency=high）自动升级给人工；评论自动做摘要、情感分析、关键词提取后提醒 |
| 运营方 | 规章文档多，回答口径不统一 | RAG 从内部文档检索后再回答，答案有依据 |

## 2. 架构图

```mermaid
flowchart LR
    U[顾客 / 浏览器] -->|登录 + 提问| G[Gradio 网页<br/>app_gradio.py]
    G -->|thread_id 区分会话| A[统一 Agent<br/>capstone_final_unified_assistant.py]
    A -->|咨询类| T1[answer_faq_question<br/>先分类 再回答或升级]
    A -->|评论类| T2[analyze_and_route_comment<br/>摘要+情感+关键词 并行]
    A -->|规章类| T3[search_docs<br/>RAG 检索]
    A -->|实时信息| T4[get_weather]
    T1 --> L[OpenAI LLM]
    T2 --> L
    T3 --> V[(Chroma 向量库)]
    T4 --> S[SerpAPI 谷歌搜索]
```

## 3. 构成图

```mermaid
flowchart TB
    subgraph 前端
        F1[Gradio 聊天界面 + 账号密码登录]
    end
    subgraph AI 服务层
        A1[ReAct Agent + 会话记忆 InMemorySaver]
        A2[模式组 1：基础管道 / 结构化输出 / 对话记忆]
        A3[模式组 2：工具绑定 / 重试与备用模型 / 并行链]
        A4[模式组 3：RAG / Agent]
    end
    subgraph 外部服务
        E1[OpenAI API]
        E2[SerpAPI]
        E3[Chroma 向量库]
    end
    F1 --> A1
    A1 --> A2 & A3 & A4
    A2 & A3 --> E1
    A4 --> E2 & E3
```

## 4. 契约（Agent 和工具之间的约定）

| 工具 | 输入 | 输出 | 什么时候被调用 |
| --- | --- | --- | --- |
| `answer_faq_question` | `question: str` | 答案，或给人工的升级消息 | 用户直接问服务怎么用 |
| `analyze_and_route_comment` | `comment: str` | 摘要 + 情感 + 关键词 + 给员工的提醒 | 用户转来评论、投诉、反馈 |
| `search_docs` | `query: str` | 检索到的内部文档片段 | 问内部规章、文档内容 |
| `get_weather` | `city: str` | 谷歌搜索到的天气 | 问实时天气 |

咨询分类用 Pydantic 定义输出“合同” `InquiryClass`：`category`（类别）、`urgency`（紧急度）、`summary`（摘要）。模型必须按这个结构回答。

## 目录结构

```
01_LangChain统一AI助手/
├── PatternGroup/
│   ├── PatternGroup1/   模式 1-3 + capstone1 FAQ 机器人
│   ├── PatternGroup2/   模式 4-6 + capstone2 评论处理流水线
│   └── PatternGroup3/   模式 7-8 + capstone3 RAG 代理
├── capstone_final_unified_assistant.py   统一助手（把三组成果作为工具挂到一个 Agent 上）
├── app_gradio.py                         Gradio 网页（带账号密码登录）
├── requirements.txt
└── 作业截图/                             10 张运行截图
```

## 8 个模式

| 模式 | 内容 | 关键技术 |
| --- | --- | --- |
| 1 基础管道 | 提示词 → 模型 → 解析器，流式输出 | LCEL `prompt \| model \| parser`、`stream()` |
| 2 结构化输出 | 用 Pydantic “合同”把咨询分类成 类别 / 紧急度 / 摘要 | `with_structured_output` |
| 3 对话记忆 | 多轮对话记住上下文 | `RunnableWithMessageHistory` |
| 4 工具绑定 | 模型自己决定调用哪个工具 | `bind_tools` |
| 5 可靠性 | 失败自动重试、切换备用模型 | `with_retry`、`with_fallbacks` |
| 6 组合链 | 多条链并行处理同一输入 | `RunnableParallel` |
| 7 RAG | 从向量库检索资料再回答 | Chroma、Embedding |
| 8 Agent | ReAct 代理自主调用谷歌搜索 | `create_agent`、SerpAPI |

## 运行方法

```bash
py -3.11 -m venv chain
chain\Scripts\activate
pip install -r requirements.txt
copy .env.example .env      # 填入自己的 API Key
python -X utf8 app_gradio.py
```

浏览器打开 `http://127.0.0.1:7860`，用 `.env` 里设置的 Gradio 账号密码登录。

## 我做了什么

1. 搭建 Python 3.11 虚拟环境 `chain`，安装依赖，配置 `.env`（OpenAI、SerpAPI、LangSmith、Gradio 登录）。
2. 在 VS Code 的 Jupyter 笔记本里逐个运行 8 个模式，理解每个模式的作用。
3. 修改 `capstone_final_unified_assistant.py` 的模块搜索路径，让统一助手能找到放在 `PatternGroup/` 下的三组模块。
4. 启动 Gradio 统一助手，用老师演示的两个问题验证：
   - “密码怎么重置？” → Agent 选择 `answer_faq_question` 工具，给出 FAQ 答案
   - “今天水原天气怎么样？” → Agent 选择 `get_weather`，经 SerpAPI 联网查到实时天气
5. 截图 10 张，按小组提交。

## 遇到的问题和解决

| 问题 | 原因 | 解决 |
| --- | --- | --- |
| `pip install` 卡住十几分钟 | 依赖解析器在大量版本里来回尝试 | 先装核心包，再分批装其余的 |
| 打印 emoji 报 `UnicodeEncodeError: 'gbk'` | Windows 中文控制台默认 GBK 编码 | 用 `python -X utf8` 运行 |
| 统一助手报 `ModuleNotFoundError: pattern2_structured_output` | 模式组文件夹多了一层 `PatternGroup/`，不在搜索路径里 | 在 `sys.path` 里同时加入两种位置 |
| VS Code 运行笔记本时扩展崩溃 | Jupyter 扩展的 zeromq 通信组件在这台电脑上崩溃（后来查明根源是用户目录开启了 EFS 加密，见项目三） | 设置 `jupyter.disableZMQSupport: true`，改由 Jupyter 服务器启动内核 |

## 截图

`作业截图/` 里：模式 1–8 各一张，统一助手 FAQ 回答一张、天气搜索一张。
