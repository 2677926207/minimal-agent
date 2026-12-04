# 最小可用 Agent · 运行与验收指南

这个项目是一个命令行 Agent。你输入自然语言，模型根据工具目录决定直接回复、调用工具，或读完工具结果再做下一步。项目使用 Python 标准库，已在 Windows PowerShell 和 Python 3.13 上验证。

## 1. 从零启动

打开 **Windows PowerShell**，进入项目目录，先跑离线验收。无需安装第三方包，也无需 API Key。

```powershell
cd "C:\Users\sym\Documents\ChatGPT\省心购测试"
python --version
python -m unittest -v
```

预期看到 8 个测试分别显示 `ok`，最后显示 `Ran 8 tests` 和 `OK`。测试使用临时数据库。要进一步核验标准库依赖，可运行 `python -S -m unittest -v`，它会跳过 Python 的 site 初始化。

要与真实模型对话，在**同一个 PowerShell** 中运行下面的命令。示例使用 DeepSeek 官方服务。第三行会提示你输入该服务签发的 API Key。

```powershell
$env:LLM_BASE_URL = "https://api.deepseek.com"
$env:LLM_MODEL = "deepseek-flash"
$env:LLM_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host "输入 DeepSeek API Key" -AsSecureString)).Password
python main.py --user A --session weather --db acceptance.sqlite3
```

看到 `用户 A · 窗口 weather` 和 `你 >` 即已启动。**PowerShell 命令在 `PS ...>` 后输入；聊天消息在 `你 >` 后输入。** 在聊天中输入 `/exit` 会返回 PowerShell。

本次验收使用同一个项目目录下的 `acceptance.sqlite3`，与默认聊天数据库 `agent.sqlite3` 分开。首次验收时由程序创建。如果要从空状态重做，请在下面所有启动命令中统一换一个新的数据库文件名。复验已有会话则保留原文件名。

## 2. 用两个窗口验证真实模型和基本循环

下面引号内的文字逐条发送，每次等 Agent 回答后再继续。用**日志里的工具名、调用顺序和最终结果**判定是否通过，模型的具体措辞可以不同。

### 窗口一 · 天气会话

使用刚启动的 `A / weather` 会话：

1. 输入“我叫小李，请回复收到。”再问“我刚才说我叫什么？”预期回答“小李”，这两轮直接对话均无需工具，终端应没有对应的工具调用日志。
2. 输入“请用计算器算一下 (12 + 8) × 3。”预期出现 `tool='calculator' status=result`，最终答案为 **60**。
3. 输入“查一下上海的天气，如果下雨，就帮我记一条待办：出门带伞。”预期**同一个 trace** 中先出现 `weather`，再出现 `todo`。上海样例为小雨、21°C，最终回答应说明模拟天气和待办是否添加成功。这一步验证模型拿到第一次工具结果后继续调用第二个工具。
4. 追问“请查一下我的待办，刚才记了什么？”预期本轮出现 `todo` 日志，清单包含“出门带伞”。

工具成功日志的形式如下。一次用户输入对应一个 trace，step 是本轮第几次请求模型；最终回复显示在 `Agent >` 后。

```text
trace=… step=1 tool='weather' status=result
trace=… step=2 tool='todo' status=result
```

### 窗口二 · 周报会话

再开一个 PowerShell，进入**相同的项目目录**，重新执行第 1 节的三行 `$env:...` 配置。然后只运行下面这条启动命令，确认标题显示 `窗口 report`：

```powershell
python main.py --user A --session report --db acceptance.sqlite3
```

1. 输入“请查我的待办清单。”首次打开 `report` 时，预期 `todo` 返回空清单。
2. 输入“在资料库搜索‘周报’，按查到的格式写一个周报提纲，并添加待办：周五提交周报。”预期先出现 `search`，再出现 `todo`。提纲应覆盖本周进展、风险和下周计划。
3. 在两个窗口分别输入“请查我的待办清单。”窗口一应只有带伞事项，窗口二应只有周报事项。
4. 分别输入 `/exit`，在各自终端重新执行原启动命令，再查待办。两个窗口应各自恢复原清单。在窗口一问“我叫什么？”，应仍能回答“小李”。

**会话由数据库文件、`--user` 和 `--session` 共同定位。** 两个终端都用 `--user A --session weather` 连接同一数据库，就会继续同一个会话。需要独立会话时，请使用不同的 session 名。

## 3. 逐项核验实现与边界

### 自研 Runtime、工具注册与输出解析

在 PowerShell 中运行以下命令，打印实际提供给模型的工具目录：

```powershell
python -c "import json; from agent_tools import default_registry; print(json.dumps(default_registry().catalog(), ensure_ascii=False, indent=2))"
```

应看到 `calculator`、`search`、`weather`、`todo` 四项，每项有 `name`、`description` 和 `parameters`。搜索使用本地样例文档，天气使用北京、上海、杭州的固定样例，待办写入 SQLite。

沿着 [CLI 入口](main.py) 的 `main()` → [运行时](runtime.py) 的 `Runtime.chat()` → [工具注册表](agent_tools.py) 的 `Registry.call()` 可以核对完整流程。每一步都把工具目录交给模型；`parse()` 解析模型返回的 JSON，读出可选的公开操作说明 `decision_summary`，并区分工具调用与最终答案。例如：

```json
{"type":"tool","decision_summary":"查询上海的模拟天气","name":"weather","arguments":{"city":"上海"}}
```

```json
{"type":"final","answer":"上海的模拟天气是小雨，21°C。"}
```

题目中的思考信息在此实现为简短的公开操作说明。工具调用的说明只进入当轮上下文。工具名和参数决定实际执行的函数；最终答案结束循环。第 2 节用真实模型检验选择工具的行为，离线测试用预设的模型响应让各个执行分支可重复验证。

### Context、最大轮次与异常

- **追问和压缩。** 模型每一步收到工具目录、旧轮摘要、近期完整轮次、当前输入和本轮工具事件。近期轮次保留用户输入、工具参数与结果、最终回答。超过 6000 字符时，按完整轮次移出旧记录，摘录到最多 3000 字符的滚动摘要中。早期细节可能丢失，已保存的待办仍可通过工具查询。
- **最大轮次。** 每条用户输入最多触发 8 次模型调用，包含格式修正和最终回复。达到上限仍未得到最终答案，本轮失败，已写入的本轮待办和对话一起回滚。用户之后仍可发起新一轮。
- **异常和日志。** 工具参数错误、未知工具、计算出错都会反馈给模型修正。模型输出格式错误会留下 `protocol_error` 日志。网络异常由 CLI 报告为本轮失败。第 4 节的测试可稳定触发这些情形。

## 4. 自动化验收对照

[测试文件](test_agent.py) 中的 8 项用例都会随 `python -m unittest -v` 执行。下面列出每项的通过依据，方便从终端输出定位对应要求。

| 测试名 | 验证内容与通过条件 |
| --- | --- |
| `test_registry_and_bad_arguments` | 目录含 4 个工具；重复注册、缺参数、类型错误、多余字段和不支持的算式均被拒绝。 |
| `test_parser_and_input_validation` | 可提取公开操作说明；错误的 JSON 结构、空最终答复、不完整工具调用和空用户输入均被拒绝。 |
| `test_chat_followup_and_resume` | 完成直接回复后重新创建 Runtime，追问时模型仍收到上一轮用户输入及回答。 |
| `test_weather_todo_and_window_isolation` | 同轮连续调用工具并产生 trace；天气和周报会话分别取回各自的待办和历史；另一用户使用相同会话名时清单为空。 |
| `test_tool_errors_and_protocol_repair` | 无效输出、未知工具、除零均反馈到下一步上下文；后续有效调用算出 20。 |
| `test_step_limit_atomic_rollback` | 将步数上限降到 2，触发上限后复查，历史和刚添加的待办都为空。 |
| `test_compaction_and_recent_followup` | 将历史预算降到 500 字符后触发压缩；摘要保留“海星”，近期记录保留“周五”，两部分均在预算内。 |
| `test_network_error` | 模拟服务无法连接，验证模型适配层将网络错误转换为应用可处理的异常。 |

要单独复验一项，在项目目录运行下面的命令，把末尾的测试名替换为上表中的名称即可：

```powershell
python -m unittest -v test_agent.AgentTests.test_step_limit_atomic_rollback
```

**常见问题。** 若显示 HTTP 401，请核对本终端设置的 `LLM_BASE_URL` 和密钥是否来自同一家服务商；若两个窗口看到相同待办，请检查启动标题里的会话名。启动时看到 `你 >` 只表示 CLI 就绪，收到模型回答才表示实际 API 调用成功。
