# AI 冰箱大厨 · AI Fridge Chef

打开冰箱，看看哪些食材应该先用，再决定晚饭做什么。项目用 FastAPI 和 SQLite 在本机运行，外部模型只接入 DeepSeek。没有密钥也能录入食材、查看菜单、查询保存资料和模拟采购。

![演示库存中有五批食材，番茄与菠菜两批优先使用](docs/kitchen.png)

## 快速开始

在 `2_Code` 目录打开 PowerShell。建议使用 Python 3.11 至 3.13，仓库已包含在合成数据上训练的模型。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-access-log
```

打开 [冰箱大厨](http://127.0.0.1:8010/) 或 [接口文档](http://127.0.0.1:8010/docs)。macOS 和 Linux 使用 `.venv/bin/python`。原数据库会自动补充列和索引，升级前建议在停服状态下备份 `data/fridge.db`。

1. 在空冰箱点“用示例食材试试”，核对购买日期、包装截止日和存放方式。点击“确认入库”才会保存。
2. 在“今日菜单”查看还缺什么，或者开启“只看食材齐全”。展开菜谱可以看分步做法。做完后仅在**整批用完**时确认扣减。
3. 点右上角头像编辑过敏原和近 7 天预算。采购清单可以核对金额、撤销和模拟到货。全程没有真实交易。
4. 在“厨房助手”试试“只用冰箱里的食材推荐一道菜”或“开封的豆腐怎么保存”。明确要求采购才会建草案，最终确认始终由用户操作。

## 多道菜一起买

在「今日菜单」点「选菜搭配」，或从推荐菜点「加入搭配」。没有库存时也能从菜谱中选菜。每次选择都会按当前档案核对主料、过敏原和库存。

- **试一试**　空冰箱选「番茄炒蛋」和「胡萝卜炒蛋」。两道菜都要用鸡蛋，合并后只列番茄、鸡蛋、胡萝卜三样，模拟总价 ₩9,000。如果已有可用的鸡蛋，清单会降到 ₩4,500。
- **核对用量**　每种缺料按一份模拟包装估价。菜谱没有每人份克数，程序只能判断有哪些主料。请按人数和实际余量核对共用食材，也要核对额外配料。
- **带走清单**　可点「复制清单」。如果浏览器禁止自动复制，页面会提供可选中的纯文本。选菜和复制都不会改动库存或生成订单。未保存的选择只在当前页面保留。
- **模拟采购**　点「生成合并草案」，核对后保存。真正执行模拟采购还要在「采购清单」确认金额。库存、预算或过敏档案变化后，后端会重新核对。超预算的草案可保留，暂时不能确认。
- **厨房助手**　试试“推荐两道菜，帮我合并购物清单”。明确要求多道菜和购物清单时，助手为本次推荐合并生成一张待核对的草案。普通推荐不会生成草案。

## 接入 DeepSeek

在服务端设置环境变量 `DEEPSEEK_API_KEY`，也可将 [配置示例](.env.example) 复制为本地 `.env` 后填写。修改后重启服务。请勿把密钥放进网页、截图或提交记录。

| 操作 | 数据和处理方式 |
| --- | --- |
| 文字规划 | 默认 `deepseek-flash`，可选 `deepseek-v4-pro`。模型只返回任务类型和筛选条件，后端按本机档案计算推荐。 |
| 拍照识别 | 使用 [DeepSeek 图像理解](https://api-docs.deepseek.com/zh-cn/guides/vision/)。支持 JPG、PNG、WebP 静态照片，上限 8 MB、2400 万像素。发送前移除元数据、将长边缩至最多 1280 像素。去重后仅保留目录内候选项。 |
| 保存问答 | 本地通过主题与 TF-IDF 检索，模型只能选择本地资料段落的编号。原文和出处由程序返回，检索不到时说明不确定。 |
| 本地功能 | 手动录入、菜单排序、过敏过滤、模拟采购和周报不调用大模型。网络异常时可以继续本地使用。 |
| 用量 | 仅在本机 `logs/` 保存路由模板、耗时、用量和事件状态。未配置价格时费用留空。可按 [官方价目](https://api-docs.deepseek.com/zh-cn/quick_start/pricing/) 填写每百万 token 的美元单价。 |

只有主动识别照片或提交助手问题时才请求 [DeepSeek 官方 API](https://api-docs.deepseek.com/zh-cn/)。请避开人脸和私人信息。程序未提供登录系统，切换档案仅用于本机分类，请勿将服务直接暴露到公网。

## 计算规则和边界

- 库存按批次管理。同名新旧两批分别判断，购买日、开封日、存放方式和包装截止日共同限制估算时间。未定义的保存方式不能套用冷藏值。进入推荐时跳过待核对批次。
- 推荐得分为 `2 × 临期度 + 覆盖率 − 0.3 × 缺料数`。临期度是各可用主料 `1 / (1 + 剩余天数)` 之和。先过滤登记过敏原，再按得分取前两道。做菜前复核批次和档案，缺料时不扣任何一项。
- 已确认和已到货的订单都占用滚动 7 天预算。确认时重新检查金额、过敏原、当前限额和库存变化。确认后 30 分钟内且尚未到货可撤销。到货和入库在同一事务中完成。库存的演示日期不改变预算或撤销时限。
- 27 种食材、16 道家常菜和 7 类过敏标签只覆盖项目目录。XGBoost 使用合成家庭数据，估算时间只用于安排提醒。实际安全性还取决于包装说明、食材状态、冷链、额外配料及交叉接触情况。参阅 [保存资料](docs/storage_guide.md)、[过敏原对照](docs/allergen_reference.md) 和 [烹饪温度参考](https://www.foodsafety.gov/food-safety-charts/safe-minimum-internal-temperatures)。

## 验证和复现

在已激活项目虚拟环境的终端运行以下命令。

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python eval/run_eval.py
```

测试使用临时数据库和临时日志。即使配置了密钥，默认评估仍然离线。[评估结果](eval/results.md) 标明了合成数据的范围。问答评估只检查关键词和拒答行为，不能代表实际食品安全判断能力。

- 真正调用 DeepSeek 需要显式使用 `--live`。加 `--deepseek-baseline` 可做同一模型的直接提问对照。联网评估可能计费，报告写入 Git 忽略的 `eval/results.local.md`。
- 实拍评估需准备有授权的照片和 [标注文件](eval/photos/labels.example.json)，并加 `--live --photos` 才会上传。仓库未提供个人照片或实拍准确率。
- 如需复现课程训练流程，依次运行 `python train/make_sample_data.py` 和 `python train/train_model.py`。它们会更新合成数据和模型文件。请只加载可信来源的模型。

## 课程资料

这是小组期末项目。课程版本的工程开发由我负责，四位成员按组件分工发表。开发和文档整理过程中使用了 AI 编程助手。原始 [英文设计文档](../1_Document/AI_Fridge_Chef_Design_EN.pdf)、[架构图](../1_Document/architecture_diagram.png) 和 [演示材料](../3_Demo/) 保留了交付时的设计与评估。当前可运行版本以本目录为准。

## 组件模块与课程发表分工（追溯表里的 C）

| 组件 | 功能 | 代码 | 代码开发 | 课程发表讲解 |
| --- | --- | --- | --- | --- |
| C1 识别 → 确认 → 库存 | 照片 → 食材清单（置信度、needs_review、过敏原标记）→ 用户确认 → 入库，做菜扣库存 / 扔掉记标签 / 每周报告 | `app/routers/advise.py`（recognize）、`app/routers/inventory.py`、`app/services/vision.py`、`app/db.py` | 成员 A | 成员 A（D1） |
| C2 剩余天数 | 合成数据（80 户×180 天）、0.4 分位 XGBoost、保质期表基线 | `app/routers/predict.py`、`app/services/shelf.py`、`train/` | 成员 A | 成员 B（D2） |
| C3 推荐 + 过敏 | 临期优先评分、过敏硬过滤、2 道菜 + 来源 | `app/routers/advise.py`（recommend）、`app/services/recipes.py`、`app/services/fridge.py`、`app/routers/profile.py` | 成员 A | 成员 C（D3） |
| C4 保存问答 | TF-IDF 检索、资料选段和出处链接 | `app/routers/ask.py`、`app/services/rag.py`、`docs/` | 成员 A | 成员 C（D4） |
| C5 下单 + 代理 | 上限 / 确认 / 30 分钟撤销 / 到货自动入库，AI 代理 | `app/routers/order.py`、`app/services/grocery.py`、`app/routers/agent.py`、`app/services/agent.py` | 成员 A | 成员 D（D5） |
| 共用 | Token 成本日志、Pydantic 契约、前端页面 | `app/cost.py`、`app/schemas.py`、`app/main.py`、`static/index.html` | 成员 A | 成员 D |
| 评估 | M1–M7 自动化评估脚本 | `eval/` | 成员 A | 全员按各自组件说明 |

## 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST / GET | `/profile`、`/profile/{user_id}` | 过敏原 + 每周下单上限 |
| POST | `/advise/recognize` | 识别照片或手动输入，逐行返回置信度、类别、过敏原和复核标记 |
| POST | `/inventory` | 用户确认后的食材入库 |
| GET | `/inventory/{user_id}?today=` | 在库食材 + 剩余天数（按剩余天数排序） |
| POST | `/inventory/{id}/status` | 用完了 / 扔掉了（扔掉同时写 `discard_events`） |
| POST | `/inventory/cook` | 做菜时确认各主料批次，全部可用才扣减 |
| GET | `/inventory/{user_id}/report?today=` | 统计近 7 天的用完量、丢弃量、估算浪费及与前一周期的差额 |
| DELETE | `/inventory/{user_id}` | 仅清空在库食材，保留历史和报告 |
| POST | `/predict` | 剩余天数 + 范围，标明 XGBoost 还是保质期表 |
| POST | `/advise/recommend` | 库存 → 临期提醒 + 2 道菜，`today` 可模拟过了几天 |
| POST | `/ask` | 保存问答，返回出处，无依据 `refused: true` |
| POST | `/advise/meal-plan` | 提交 `user_id`、可选的 `today` 和 `dish_names`，返回可选菜谱、共用主料、缺料估价和剩余预算。空数组可只查目录 |
| POST | `/order/meal-draft` | 提交同一组菜名、预览的缺料名称 `expected_items` 和金额 `expected_total`。后端重新计算，清单或合计已变化时返回 409 |
| POST | `/order/draft` | 缺的食材 → 订单草案（检查每周上限） |
| POST | `/order/{id}/confirm` | 带确认金额下单（金额不一致 / 超上限 → 409） |
| POST | `/order/{id}/cancel` | 撤销（草案直接作废，已下单 30 分钟内可撤销） |
| POST | `/order/{id}/deliver` | 模拟到货后自动入库，已到货订单不能撤销 |
| GET | `/order/list/{user_id}` | 订单记录 |
| POST | `/agent/run`、`/agent/approve` | 生成计划和草案，批准时校验档案、运行编号与确认金额 |
| GET | `/status` | 本地目录、模型配置状态和支持的存放方式 |
| POST | `/inventory/{id}/open` | 记录开封日期 |
| GET | `/order/budget/{user_id}` | 滚动 7 天的预算、已用与剩余额度 |

## 工程来源

FastAPI 路由与 Pydantic 契约参考课程 `fastapi_practice`，检索思路参考课程 `ai-rag`，验证集优于基线才启用模型的规则参考 Model Serving 讲义。应用、仿真、训练、评估与菜谱为项目开发内容，依赖见 [requirements.txt](requirements.txt)。采购价格和平台均为模拟数据。
