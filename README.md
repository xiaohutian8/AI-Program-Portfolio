# AI 冰箱大厨 · AI Fridge Chef

**冰箱里有五批食材。番茄和菠菜得先用，今晚做什么？**

[用示例食材跑一遍](05_AI冰箱大厨_期末项目/2_Code/README.md#快速开始)　·　[查看代码](05_AI冰箱大厨_期末项目/2_Code)　·　[看评估结果](05_AI冰箱大厨_期末项目/2_Code/eval/results.md)　·　[浏览五个项目](#五个项目)

[![冰箱大厨的示例库存。五批食材中，番茄和菠菜排在优先使用区](05_AI冰箱大厨_期末项目/2_Code/docs/kitchen.png)](05_AI冰箱大厨_期末项目/2_Code/README.md)

启动后点「用示例食材试试」，确认入库，再打开「今日菜单」的「只看食材齐全」。取消筛选后，还能看到其他菜缺什么、模拟采购要花多少钱。这条流程无需 API Key，也不会发起真实交易。

**计划做两道菜？** 在「今日菜单」点「选菜搭配」，试着选番茄炒蛋和胡萝卜炒蛋。冰箱里已有的主料会从采购清单扣除，两道菜都缺的鸡蛋只列一行。可以复制清单，或先存成一张模拟采购草案。

**AI Fridge Chef** is a local FastAPI and SQLite app. Track food by batch, find recipes that use what you already have, and check a simulated grocery list against a weekly budget. Only the optional photo and assistant features use DeepSeek.

<details>
<summary>English quick start · Run the fridge demo locally</summary>

From the repository root, use Python 3.11–3.13 in a virtual environment. The UI is in Chinese.

```sh
cd "05_AI冰箱大厨_期末项目/2_Code"
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-access-log
```

Open the [local kitchen](http://127.0.0.1:8010/). On an empty inventory, choose **用示例食材试试** (sample ingredients), then **确认入库** (confirm). In **今日菜单** (today’s menu), toggle **只看食材齐全** to filter for recipes that need no extra ingredients. Choose **选菜搭配** to combine several recipes. The list shows which dishes share each missing ingredient and estimates one pack per item.

The included model was trained on synthetic data. Its estimates are for planning. It cannot certify freshness or allergen safety. The local server has no sign-in and should stay on loopback.

</details>

### 代码里值得看的三个地方

- [库存与菜单](05_AI冰箱大厨_期末项目/2_Code/README.md#计算规则和边界)按批次管理同一种食材，先过滤已登记的过敏原，再考虑临期程度和缺料数。
- [保存问答](05_AI冰箱大厨_期末项目/2_Code/docs/storage_guide.md)能查到资料出处。模型只选资料编号，原文由程序读取。
- [评估脚本](05_AI冰箱大厨_期末项目/2_Code/eval/run_eval.py)可以在本地重跑。预测模型用的是合成数据，估算只用于安排提醒，不能据此判断食品安全。

## AI 程序课程作品集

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

## 五个项目

| 项目 | 利益相关者与价值 | 核心技术 | 结果 |
| --- | --- | --- | --- |
| [01 LangChain 统一 AI 助手](01_LangChain统一AI助手/README.md) | 顾客随时得到答案；客服不再被重复咨询淹没，紧急咨询自动升级给人工 | LangChain、OpenAI、RAG、Agent、Gradio | 8 个模式全部跑通；统一助手能回答 FAQ、联网查天气 |
| [02 FastAPI 模型服务](02_FastAPI模型服务/README.md) | 把模型做成别人能调用的 API（练习，为期末项目打基础） | FastAPI、Pydantic、Uvicorn、Swagger UI | 7 个练习全部启动并通过接口测试 |
| [03 AI 语音翻译服务](03_AI语音翻译服务/README.md)（期末项目底座） | 语言不通的人直接说话就能翻译；运营方只让登录用户调用收费的大模型 | FastAPI、Whisper、OpenAI、Java 17、JWT、bcrypt、MariaDB、Docker | 注册 → 登录 → 令牌 → 翻译全链路跑通；无令牌返回 401 |
| [04 RAG 知识问答服务](04_RAG知识问答服务/README.md) | 员工用自然语言查组织资料（新闻、PDF），回答有出处、不乱编 | FastAPI、FAISS、OpenAI Embeddings、gpt-4o、Vue 3 | 界面和回答改成中文；修复前后端字段不一致；网页、PDF 两种来源都能问答 |
| [05 AI 冰箱大厨（期末项目）](05_AI冰箱大厨_期末项目/2_Code/README.md) | 按批次管理食材，按过敏档案和剩余时间推荐菜单，缺料时核对预算 | FastAPI、SQLite、XGBoost、TF-IDF、DeepSeek 看图与规划、模拟采购 | 合成数据上 XGBoost MAE 为 0.75 天，基线为 0.97 天。问答和拒答 12/12，过敏过滤 8 组，订单 11/11，库存 4/4。[评估明细](05_AI冰箱大厨_期末项目/2_Code/eval/results.md) |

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
├── 05_AI冰箱大厨_期末项目/   1_Document/（最终英文设计文档 PDF/DOCX、高清架构图、企划书）+ 2_Code/（全部代码与评估）+ 3_Demo/（解说稿、幻灯片、双语字幕）
└── 课堂笔记/                 11/09、11/23、11/30、12/07 课堂内容整理
```

## 说明

- 01–04 的基础代码来自课程实践资料；05（AI 冰箱大厨）为小组期末项目，**全部代码开发（C1–C5 后端服务、XGBoost 预测与合成数据模拟、RAG 检索拒答、下单安全闭环、AI Agent、前端页面及评估脚本）均由我独立完成**，课程演示与发表环节由 4 位组员按组件分工各自讲解。
- 环境搭建、排错和文档整理时使用了 AI 编程助手辅助，并逐项代码审阅与实测验证，对应课程强调的“给 AI 安排工作、验证 AI 的结果”。
- API Key、密码等敏感信息都没有放进来，用 `.env.example` 代替，运行前复制成 `.env` 填入自己的值。

## 完成进度

- [x] 期末项目：最终英文服务设计文档（[AI_Fridge_Chef_Design_EN.pdf](05_AI冰箱大厨_期末项目/1_Document/AI_Fridge_Chef_Design_EN.pdf)）、大字号系统架构图（[architecture_diagram.png](05_AI冰箱大厨_期末项目/1_Document/architecture_diagram.png)）、全部代码、评估脚本、演示解说稿、幻灯片与中英双语字幕
- [x] 期末项目：P→F→C→M→D 追踪表、课程版 19 个 API 路由与功能映射、安全护栏汇总及 4 人发表分工
- [ ] 期末项目后续迭代：真实家庭冰箱标注照片集（M1）与真实问卷访谈数据采集
- [ ] 期末项目演示视频（13.7 MB，随课程提交包单独交付，未放入仓库）
