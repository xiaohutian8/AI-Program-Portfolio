# AI Fridge Chef（AI 冰箱大厨）— 源代码

拍一张冰箱照片 → 用户确认食材 → 告诉你哪些要先用、今晚做哪 2 道菜；保存问题有出处地回答，没有依据就说“不确定”。

> 角色分工原则（评分 B2）：**数字、预测、排名、事实查询由代码和数据库完成；LLM 只负责看懂照片、写一句解释。**

## 运行方法（Windows，Python 3.11）

```bash
py -3.11 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env            # 可选：填 OPENAI_API_KEY 才能用拍照识别和 AI 解释
python train/make_sample_data.py  # 生成模拟训练数据（只用来跑通流程）
python train/train_model.py       # 训练剩余天数模型，并和基线比较
python -m uvicorn app.main:app --port 8010
```

- 页面：http://127.0.0.1:8010
- API 文档（项目文档里的 API 列表截图）：http://127.0.0.1:8010/docs
- 评估：`python eval/run_eval.py`（加 `--gpt-baseline` 会同时跑“直接问 GPT”的对比，需要 API Key），结果写到 `eval/results.md`
- 每次请求的成本：`logs/cost_log.csv`（在 `.env` 里填 `PRICE_IN_PER_M` / `PRICE_OUT_PER_M` 后才会算出金额）

不填 API Key 也能完整运行：手动输入食材代替拍照；问答直接返回检索到的资料原文；解释用模板句。

## 组件与负责人（追溯表里的 C）

| 组件 | 功能 | 代码 | 负责人 |
| --- | --- | --- | --- |
| C1 冰箱建议 | F1 拍照识别 → 人工确认 → 推荐菜 | `app/routers/advise.py`、`app/services/vision.py`、`app/services/recipes.py` | （填写） |
| C2 剩余天数预测 | F2 预测还能放几天，提醒先用 | `app/routers/predict.py`、`app/services/shelf.py`、`train/` | （填写） |
| C3 保存问答 | F3 有出处的问答 + 拒答 | `app/routers/ask.py`、`app/services/rag.py`、`docs/` | （填写） |
| C4 档案与过敏规则 | F4 按过敏原排除菜 | `app/routers/profile.py`、`app/db.py`、`data/ingredients.csv` | （填写） |
| C5 AI 代理 | F5 按目标自己选择工具、写报告、草拟购物清单（需批准） | `app/routers/agent.py`、`app/services/agent.py` | （填写） |
| 共用 | 成本记录、契约、页面 | `app/cost.py`、`app/schemas.py`、`app/main.py`、`static/index.html` | （填写） |
| 评估 | M1–M4 | `eval/` | （填写） |

## 端点

| 方法 | 路径 | 组件 | 说明 |
| --- | --- | --- | --- |
| POST | `/profile` | C4 | 保存用户过敏原 |
| GET | `/profile/{user_id}` | C4 | 读取档案 |
| POST | `/advise/recognize` | C1 | 照片（或手动输入）→ 食材 + 置信度 + `needs_review` |
| POST | `/advise/recommend` | C1 + C2 + C4 | 确认后的食材 → 先用哪些 + 2 道菜（已排除过敏菜） |
| POST | `/predict` | C2 | 每样食材剩余天数 + 范围，标明用的是模型还是基线 |
| POST | `/ask` | C3 | 保存问答，返回出处；超出范围或无依据时 `refused: true` |
| POST | `/agent/run` | C5 | 目标 + 确认后的食材 → 工具调用过程、报告、待批准动作 |
| POST | `/agent/approve` | C5 | 批准 / 驳回购物清单草案 |

## 安全机制（评分 B2）

- **人工确认**：识别结果置信度 < 0.7 或命中过敏原时 `needs_review: true`，页面要求用户勾选确认后才推荐。
- **防幻觉食材**：视觉模型只能从食材目录里选，目录外的名字直接丢弃；手动输入目录外的食材返回 422。
- **拒答规则**：问题里没有资料库认识的食材 / 过敏原词，或检索相似度低于阈值 → 回答“不确定”。
- **过敏规则由代码判断**：查 `data/ingredients.csv` 的过敏原，含用户过敏原的菜直接排除，不交给 LLM。
- **模型只在比基线好时才用**：`train_model.py` 比较 MAE，模型不如基线就继续用保质期表。
- **过期食材**：剩余天数 < 0 的食材不参与推荐，并提醒检查后丢弃。
- **代理的数值依据限制**：报告里出现工具结果之外的数字 → 不采用，换成模板报告。
- **批准关口**：代理只生成购物清单草案，`/agent/approve` 批准后才生效。
- **执行记录**：每次代理运行的工具调用、输入输出、批准记录写入 `logs/agent_runs.jsonl`。

## 代码来源（提交要求）

| 来源 | 文件 |
| --- | --- |
| 基于课程代码 | FastAPI 结构（路由器、Pydantic 契约、`include_router` 后再挂静态文件）参考课程 `fastapi_practice`；RAG 思路参考课程 `ai-rag`；“模型只在优于基线时使用”参考课程 Model Serving 讲义 |
| 自行编写 | `app/` 下全部代码、`train/`、`eval/`、`static/index.html`、`data/recipes.json`（家常菜，团队自编） |
| 外部开源（库） | FastAPI、Pydantic、scikit-learn、pandas、OpenAI Python SDK（见 `requirements.txt`） |
| 编写时使用了 AI 编程助手 | 代码骨架由 AI 编程助手生成，组员审阅、修改并负责讲解（如需注明请保留这一行） |

## 还要补的（交之前）

1. **真实数据（M2）**：`data/sample_items_SYNTHETIC.csv` 是按假设规则生成的模拟数据，只能证明流程跑得通，**不能当效果证明**。组员记录 2–3 周的真实食材（类别、存放、开封、购买日、哪天坏掉 / 扔掉），存成同样列名的 CSV，再运行 `python train/train_model.py 你的文件.csv`。
2. **核对资料（C3）**：`docs/` 和 `data/shelf_life.csv` 里的天数是草稿，提交前对照权威来源（如 USDA FoodKeeper）核实，并在文档里写上来源链接。
3. **M1 怎么评估**：组员拍 20 张左右冰箱照片放到 `eval/photos/`，在 `eval/photos/labels.json` 里写上每张的真实食材，再统计识别的准确率 / 召回率（可在 `run_eval.py` 里补一个 `eval_vision()`）。
4. **成本**：在 `.env` 填上当前单价，跑几次拍照识别，从 `logs/cost_log.csv` 取平均每次请求成本，写进项目文档。
5. 把上面表格的“负责人”填上；每个人要能讲清自己负责的代码。
