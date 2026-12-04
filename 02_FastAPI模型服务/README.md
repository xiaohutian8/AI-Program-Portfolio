# 项目二：FastAPI 模型服务实践

用 7 个小练习掌握“把 AI 模型做成 API 服务”的基本功。重点是**请求与响应的契约**：端点只接受约定格式的请求，也只按约定格式回答。

- 课程：亚洲大学《AI 程序》(IS143111)，2026-11-09、11-23 课堂实践
- 基础代码：课程实践资料 `fastapi_practice.zip`（课程原版说明见 `README_课程原版.md`）

## 7 个练习

| 练习 | 掌握的内容 | 端点 |
| --- | --- | --- |
| ex1 应用与路由 | `APIRouter` 按功能分组、自动加前缀；`def` 与 `async def` + `await` 的区别 | `GET /notes/ping`、`/notes/slow-ping`、`/health` |
| ex2 接收请求的 3 种方式 | 路径参数、请求体、文件上传 | `GET /notes/{note_id}`、`POST /notes`、`POST /notes/upload` |
| ex3 Pydantic 契约 | 请求模型 `ItemCreate` + 响应模型 `Item`；类型不符自动返回 422 | `POST /items` |
| ex4 响应与错误处理 | `HTTPException` 返回明确的错误码 | `GET /items/{item_id}` |
| ex5 生命周期与静态页 | 启动事件；模型 eager（启动即加载）vs lazy（请求时加载） | `GET /ping` + 静态页面 |
| ex6 运行与自动文档 | Uvicorn 启动、用环境变量切换行为、`/docs` Swagger UI | `GET /greet` |
| ex7 综合笔记 API | 把 1–6 拆成 `main.py` / `schemas.py` / `routers/` 的项目结构 | 5 个端点 + 仪表盘 |

## 运行方法

```bash
py -3.11 -m venv fastapi
fastapi\Scripts\activate
pip install -r requirements.txt
uvicorn ex1_router_structure:app --reload
```

浏览器打开 `http://127.0.0.1:8000/docs`，在 Swagger UI 里点 Try it out → Execute 测试。换练习前先 Ctrl+C 停掉上一个（都用 8000 端口）。ex5、ex7 要先 `cd` 进各自的文件夹再运行 `uvicorn main:app --reload`。

## 我做了什么

1. 按 README 新建独立的 `fastapi` 虚拟环境（不装进 LangChain 的环境，避免和 Gradio 依赖的 FastAPI 版本冲突），安装固定版本的依赖。
2. 7 个练习逐个启动，读取每个服务的 `/openapi.json` 确认端点都注册成功。
3. 跟着课堂在 Swagger UI 里测试：
   - ex1：`/notes/ping` 立即返回 pong，`/notes/slow-ping` 等 0.5 秒才返回，体会同步和异步的区别
   - ex2：查 1、2 号笔记有结果，查 3 号返回“找不到”；上传 `example.txt` 后注册为 5 号，再用 `GET /notes/5` 查回完整内容
   - ex3：故意把 price 填成文字，得到 422 错误，验证“合同”在起作用
4. 课堂笔记整理在 `../课堂笔记/`。

## 遇到的问题和解决

| 问题 | 原因 | 解决 |
| --- | --- | --- |
| 切换到 ex2 后浏览器里仍显示 ex1 | 用 `--reload` 启动时有父子两个进程，只关父进程，子进程还占着 8000 端口 | 按端口找到占用的进程一起结束，再启动新练习 |

## 学到的要点

- REST API 4 种基本操作：GET 查询、POST 新增、PUT 修改、DELETE 删除
- 返回码：200 正常、404 不存在、422 格式不符合契约
- `--reload` 只在开发时用，正式上线不用（会持续监视代码，有额外开销）
- API Key 等敏感信息不写进代码，放在 `.env` 或环境变量里
