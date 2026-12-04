# 项目三：AI 语音翻译服务 + Java 认证（期末项目底座）

一个可以说话、实时翻译的 AI 语音助手，必须先登录拿到 JWT 令牌才能使用。这是课程指定的期末项目底座，小组会在此基础上按企划书改造。

- 课程：亚洲大学《AI 程序》(IS143111)，2026-11-23 课堂实践
- 基础代码：课程实践资料 `voice-ai.zip`、`auth-server.zip`、`mariadb_tmplt.zip`（课程原版说明见 `voice-ai/readme_课程原版.md`）

## 1. 利益相关者、痛点与价值

老师的出发点：AI 正在走向现实世界（物理 AI），最基本的是和人对话的接口，所以先做一个能听懂人说话并翻译的服务；要达到商业级别，还必须有认证和安全。

| 利益相关者 | 痛点 | 这个 AI 服务提供的价值 |
| --- | --- | --- |
| 使用者（说不同语言的人） | 语言不通，打字翻译慢，打断对话 | 直接说话 → 识别 → 翻译成目标语言 → 播放语音（支持 en / zh / ko / ja / vi） |
| 服务运营方 | 大模型 API 按次收费，不能让任何人随便调用 | 只有注册并登录、持有令牌的用户才能用；无令牌一律 401 |
| 开发团队 | 认证和 AI 功能混在一起难维护 | 认证（Java）和 AI 服务（FastAPI）分成两个独立服务，靠 JWT 契约对接 |

> 具体服务给谁用（例如留学生和韩国教授、医院、店铺），按小组企划书来定，见最后的“待补充”。

## 2. 架构图

```mermaid
flowchart LR
    B[浏览器<br/>录音 / 选目标语言] -->|① POST /api/login| J[Java 认证服务器<br/>:8080]
    J <-->|读写用户| D[(MariaDB<br/>Docker :53301)]
    J -->|② Set-Cookie: ACCESS_TOKEN| B
    B -->|③ POST /stt-tts/<br/>录音 + Cookie| F[FastAPI 语音 AI<br/>:8008]
    F -.->|共享 JWT 密钥<br/>SECRET_KEY / ISSUER| J
    F -->|识别| W[faster-whisper<br/>本地运行]
    F -->|翻译 gpt-4o-mini<br/>语音合成 tts-1| O[OpenAI API]
    F -->|④ 识别文本 + 译文 + MP3| B
```

## 3. 构成图

```mermaid
flowchart TB
    subgraph 前端
        P1[登录 / 注册页面 HTML+JS]
        P2[语音翻译页面 index.html / stt-tts.html]
    end
    subgraph 后端
        subgraph Java 认证服务 8080
            J1[注册：bcrypt 加密密码]
            J2[登录：签发 JWT + 会话 Cookie]
        end
        subgraph FastAPI 语音 AI 8008
            F1[JWT 校验 get_current_user]
            F2[路由 /stt /tts /stt-tts]
            F3[服务层 stt_service / processor_service / tts_service]
        end
    end
    subgraph 数据与基础设施
        D1[(MariaDB sql_db.users)]
        D2[Docker Compose]
        D3[.env 环境变量]
    end
    subgraph AI
        A1[faster-whisper 语音识别]
        A2[OpenAI gpt-4o-mini 翻译]
        A3[OpenAI tts-1 语音合成]
    end
    P1 --> J1 & J2
    P2 --> F1 --> F2 --> F3
    J1 & J2 --> D1
    F3 --> A1 & A2 & A3
```

## 4. API 契约（请求 → 响应）

| 服务 | 端点 | 请求 | 响应 |
| --- | --- | --- | --- |
| 认证 | `POST /api/signup` | 表单 `username`、`password` | 成功 302 跳到 `/login`；用户名重复 400 |
| 认证 | `POST /api/login` | 表单 `username`、`password` | 200 `{"ok":true,"redirectPath":"/index.html","redirectPort":8008}` + Cookie `ACCESS_TOKEN`（JWT）；失败 401 |
| 认证 | `GET /api/auth/check` | Cookie | 当前登录状态 |
| 认证 | `POST /api/logout` | Cookie | 清除会话 |
| 语音 AI | `POST /stt/` | Cookie + 音频文件 `audio` | `{"text": 识别结果, "user": …}` |
| 语音 AI | `POST /tts/` | Cookie + 表单 `text` | `{"message": …, "file_path": "/uploads/xxx.mp3"}` |
| 语音 AI | `POST /stt-tts/` | Cookie + `audio`（.webm）+ `target_language`（en/zh/ko/ja/vi） | 识别文本 + 译文 + MP3 地址；语言不支持或不是 .webm → 400 |
| 语音 AI | 所有页面和接口 | 没有 `ACCESS_TOKEN` | 401 `Not authenticated` |

**服务边界**：认证服务只负责“你是谁”，语音 AI 只负责“做翻译”。两者之间唯一的约定是 JWT 的密钥和签发者（`SECRET_KEY`、`ISSUER`）必须一致——老师说 AI 最容易出错的就是这种边界连接的地方，所以重点验证了这里（见“我做了什么”第 5 步）。

| 目录 | 内容 | 技术 |
| --- | --- | --- |
| `auth-server/` | 注册、登录、签发 JWT | Java 17、Gradle、JWT（auth0）、bcrypt、MariaDB JDBC |
| `voice-ai/` | 语音识别 + 翻译 + 语音合成 | FastAPI、faster-whisper、OpenAI（gpt-4o-mini、tts-1）、FFmpeg |
| `mariadb/` | 数据库容器配置 | MariaDB 10.5、Docker Compose |

## 运行方法（Windows）

需要：Python 3.11、Java 17、Docker Desktop、FFmpeg。

```bash
# 1. 数据库（先 copy .env.example .env 并填 root 密码；
#    数据目录 data/ 太大没放进来，第一次启动后要按 SimpleAuthServer.java 开头注释里的 SQL 建 sql_db 和 users 表）
cd mariadb
docker compose -p maria_db -f maria_db.yml up -d

# 2. 认证服务器（8080）
cd auth-server
gradlew.bat installDist
app\build\install\app\bin\app.bat

# 3. 语音 AI（8008）
cd voice-ai
py -3.11 -m venv venv311
venv311\Scripts\activate
pip install -r requirements.txt "setuptools<81"
copy .env.example app\.env      # 填入 OpenAI API Key
python -m uvicorn app.main:app --host 0.0.0.0 --port 8008
```

浏览器打开 `http://localhost:8080/signup` 注册 → 登录后自动跳到 `http://localhost:8008/index.html`。

## 我做了什么

1. 搭建运行环境：安装 Java 17，修复无法启动的 Docker Desktop，用 Docker 启动 MariaDB。
2. 为语音 AI 建虚拟环境，装好依赖（含 PyTorch、Whisper），配置 `.env`。
3. 把数据库容器端口改成和认证服务器代码一致的 `53301`，补上模板缺少的 `.env`（数据库 root 密码）。
4. 编译并启动认证服务器，与语音 AI 连接。
5. 用测试账号验证整条链路：
   - 注册 → 登录返回 200，并发放 `ACCESS_TOKEN` Cookie
   - 带令牌访问翻译页面返回 200；不带令牌返回 401（`Not authenticated`）

## 遇到的问题和解决

| 问题 | 原因 | 解决 |
| --- | --- | --- |
| Docker Desktop 一启动就报错退出（从 9 月起一直如此） | 残留的 Unix 套接字文件（`sailor-ingest.sock`、`engine.sock`）系统无法访问，Windows 下删不掉 | 从 WSL（Ubuntu）里用 `rm` 删除，Docker 恢复正常 |
| Gradle 编译报 `Unable to establish loopback connection` | Java 的 NIO 选择器要在临时目录创建 Unix 套接字，失败 | 写了小程序逐个目录测试，发现只有 `AppData` 下失败；该目录开启了 **EFS 文件加密**，加密目录里无法创建套接字。把 Java 的临时目录指到未加密的文件夹（`-Djava.io.tmpdir`、`-Djdk.net.unixdomain.tmpdir`） |
| 语音 AI 启动报 `No module named 'pkg_resources'` | 新版 setuptools 移除了这个模块，而 ctranslate2 还在用 | 安装 `setuptools<81` |
| 认证服务器连不上数据库 | 代码里写的是 53301 端口，模板容器映射的是 3379 | 在 `maria_db.yml` 里同时映射 53301 |

## 设计要点和上线前还需要的

- 两个服务靠同一把 JWT 密钥对接：一个签发令牌，一个校验令牌
- 用户密码用 bcrypt 加密后再存库；API Key 放在 `.env`，不写进代码
- 主机名用 `127.0.0.1`：Chrome 只允许 HTTPS 或本机页面使用麦克风
- 上线还需要：认证服务升级为 Spring Boot、换 HTTPS、数据库密码改为环境变量注入、容器化部署（`voice-ai/` 已有 Dockerfile）
- 同时发布的独立 RAG 服务（`ai-rag.zip`）尚未接入认证，可作为期末项目的扩展方向

## 待补充（期末项目：按小组企划书改造这个底座）

老师的要求：用这套代码模板，按小组企划的点子重新构建画面和流程，连接起来运行。

- [ ] 小组企划：目标利益相关者是谁、痛点是什么、提供什么价值（更新第 1 节）
- [ ] 改造后的架构图和构成图（更新第 2、3 节）
- [ ] 新增或修改的端点契约（更新第 4 节）
- [ ] 小组成员和分工，我负责的部分
- [ ] 演示截图或录屏：注册 → 登录 → 说话 → 翻译结果
