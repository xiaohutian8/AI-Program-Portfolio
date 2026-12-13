# AI Fridge Chef（AI 冰箱大厨）— 源代码

拍一张冰箱照片 → 用户确认食材 → 告诉你哪些要先用、今晚做哪 2 道菜；保存问题有出处地回答，没有依据就说“不确定”。

> 角色分工原则（评分 B2）：**数字、预测、排名、事实查询由代码和数据库完成；LLM 只负责看懂照片、写一句解释。**
>
> **开发说明**：本项目为小组期末项目，**全部工程代码（C1–C5 后端服务、合成数据模拟与 XGBoost 训练、TF-IDF RAG 与拒答、下单三道关与 AI Agent、前端页面及自动化评估脚本）均由石俊毅（Shi Junyi）独立编写完成**；下表中的“发表讲解分工”对应课程结课发表与答辩演示的 4 人协作安排。

## 系统架构图

![AI Fridge Chef 系统架构图](../1_Document/architecture_diagram.png)

完整英文设计文档见：[AI_Fridge_Chef_Design_EN.pdf](../1_Document/AI_Fridge_Chef_Design_EN.pdf)（含五框架设计、ChatGPT 对比、P→F→C→M→D 追踪表、安全护栏、19 个 API 参考与评估结果）。

## 运行方法（Windows，Python 3.11）

```bash
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # 可选：填 OPENAI_API_KEY 才能用拍照识别和 AI 解释
python train/make_sample_data.py  # 生成合成数据（库存、购买/消耗/丢弃、订单）→ data/synthetic/
python train/train_model.py       # 训练 XGBoost，并和保质期表比较 MAE
python -m uvicorn app.main:app --port 8010
```

- 页面：http://127.0.0.1:8010 （顶部“演示时钟”可以模拟过了几天）
- API 文档：http://127.0.0.1:8010/docs
- 评估：`python eval/run_eval.py`（加 `--gpt-baseline` 同时跑“直接问 GPT”的对比，需要 API Key），结果写到 `eval/results.md`
- 日志：`logs/cost_log.csv`（每次请求成本）、`logs/orders.jsonl`（下单）、`logs/agent_runs.jsonl`（代理）

不填 API Key 也能完整运行：手动输入食材代替拍照；问答返回检索到的资料原文；解释用模板句；代理用固定规则。

## 组件模块与课程发表分工（追溯表里的 C）

| 组件 | 功能 | 代码 | 代码开发 | 课程发表讲解 |
| --- | --- | --- | --- | --- |
| C1 识别 → 确认 → 库存 | 照片 → 食材清单（置信度、needs_review、过敏原标记）→ 用户确认 → 入库；做菜扣库存 / 扔掉记标签 / 每周报告 | `app/routers/advise.py`（recognize）、`app/routers/inventory.py`、`app/services/vision.py`、`app/db.py` | Shi Junyi | Shi Junyi（D1） |
| C2 剩余天数 | 合成数据（80 户×180 天）、0.4 分位 XGBoost、保质期表基线 | `app/routers/predict.py`、`app/services/shelf.py`、`train/` | Shi Junyi | Xu Haobo（D2） |
| C3 推荐 + 过敏 | 临期优先评分、过敏硬过滤、2 道菜 + 来源 | `app/routers/advise.py`（recommend）、`app/services/recipes.py`、`app/services/fridge.py`、`app/routers/profile.py` | Shi Junyi | Yao Guangtao（D3） |
| C4 保存问答 | TF-IDF RAG + 无依据拒答 | `app/routers/ask.py`、`app/services/rag.py`、`docs/` | Shi Junyi | Yao Guangtao（D4） |
| C5 下单 + 代理 | 上限 / 确认 / 30 分钟撤销 / 到货自动入库；AI 代理 | `app/routers/order.py`、`app/services/grocery.py`、`app/routers/agent.py`、`app/services/agent.py` | Shi Junyi | Cao Rang（D5） |
| 共用 | Token 成本日志、Pydantic 契约、前端页面 | `app/cost.py`、`app/schemas.py`、`app/main.py`、`static/index.html` | Shi Junyi | Cao Rang |
| 评估 | M1–M7 自动化评估脚本 | `eval/` | Shi Junyi | 全员按各自组件说明 |

## 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST / GET | `/profile`、`/profile/{user_id}` | 过敏原 + 每周下单上限 |
| POST | `/advise/recognize` | 照片（或手动输入）→ 每行：置信度、类别、过敏原、是否命中、`needs_review` |
| POST | `/inventory` | 用户确认后的食材入库 |
| GET | `/inventory/{user_id}?today=` | 在库食材 + 剩余天数（按剩余天数排序） |
| POST | `/inventory/{id}/status` | 用完了 / 扔掉了（扔掉同时写 `discard_events`） |
| POST | `/inventory/cook` | 做了这道菜：每样用到的食材扣一件（先扣最快到期的） |
| GET | `/inventory/{user_id}/report?today=` | 每周浪费报告：用完 / 扔掉几样、浪费金额、和上周比 |
| DELETE | `/inventory/{user_id}` | 清空库存（演示用） |
| POST | `/predict` | 剩余天数 + 范围，标明 XGBoost 还是保质期表 |
| POST | `/advise/recommend` | 库存 → 临期提醒 + 2 道菜；`today` 可模拟过了几天 |
| POST | `/ask` | 保存问答，返回出处；无依据 `refused: true` |
| POST | `/order/draft` | 缺的食材 → 订单草案（检查每周上限） |
| POST | `/order/{id}/confirm` | 带确认金额下单（金额不一致 / 超上限 → 409） |
| POST | `/order/{id}/cancel` | 撤销（草案直接作废；已下单 30 分钟内可撤销） |
| POST | `/order/{id}/deliver` | 模拟平台到货通知：订单食材自动加入库存（到货后不能撤销） |
| GET | `/order/list/{user_id}` | 订单记录 |
| POST | `/agent/run`、`/agent/approve` | AI 代理；下单需用户确认 |

## 推荐评分（代码规则）

```
得分 = 2.0 × 临期度 + 1.0 × 覆盖率 − 0.3 × 缺几样      临期度 = Σ 1 / (1 + 剩余天数)
```
已过期食材不参与；含用户过敏原的菜直接排除；返回前 2 道。

## 安全机制

- **人工确认**：置信度 < 0.7 或命中过敏原的行 `needs_review: true`，页面默认不勾选，用户确认后才入库。
- **防幻觉食材**：视觉模型只能从食材目录里选；手动输入目录外的食材返回 422。
- **过敏规则由代码判断**：查 `data/ingredients.csv`，含用户过敏原的菜直接排除。
- **模型只在比基线好时才用**；XGBoost 预测 40% 分位数，故意少高估。
- **过期食材**：不参与推荐，并提醒检查后丢弃。
- **下单三道关**：每周上限 → 带金额确认 → 30 分钟内可撤销；只有本人能确认 / 撤销。
- **拒答规则**：问答没有依据 → “不确定”。
- **代理**：报告里有工具结果之外的数字 → 换成模板报告；下单只生成草案。
- **执行记录**：成本、订单、代理运行全部写日志。

## 代码来源（提交要求）

| 来源 | 文件 |
| --- | --- |
| 基于课程代码 | FastAPI 结构（路由器、Pydantic 契约、`include_router` 后再挂静态文件）参考课程 `fastapi_practice`；RAG 思路参考课程 `ai-rag`；“模型只在优于基线时使用”参考课程 Model Serving 讲义 |
| 自行编写 | `app/` 下全部代码、`train/`（合成数据模拟器、XGBoost 训练）、`eval/`、`static/index.html`、`data/recipes.json`、`data/grocery_prices_MOCK.csv`（均由石俊毅独立完成开发） |
| 外部开源（库） | FastAPI、Pydantic、XGBoost、scikit-learn、pandas、OpenAI Python SDK（见 `requirements.txt`） |
| 编写时使用了 AI 编程助手 | 开发与文档整理过程中使用 AI 编程助手辅助，本人完成全链路设计、代码审阅、调试与测试验证 |

## 还要补的（交之前）

1. **M1 识别评估**：组员拍 10–20 张冰箱照片放到 `eval/photos/`，按 `labels.example.json` 写 `labels.json`（每张的真实食材 + 过敏原），填好 `.env` 的 API Key 后运行 `python eval/run_eval.py --gpt-baseline`，就会得到本系统和直接问 GPT 的精确率 / 召回率对比。
2. **痛点证据**：问卷 / 访谈（单人家庭每周扔几次食材），放进项目文档第 02 节。
3. **核对资料（C4）**：`docs/` 和 `data/shelf_life.csv` 的天数对照权威来源（如 USDA FoodKeeper）核实，写上来源链接。
4. **成本**：在 `.env` 填单价，跑几次拍照识别和代理，从 `logs/cost_log.csv` 取平均值。
5. 每个人要能讲清自己负责的代码（见上面表格的“负责人”）。
