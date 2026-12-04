import argparse
import json
import logging
import os
import sqlite3
import urllib.error
import urllib.request

from runtime import AgentError, Runtime, encode


def model(messages):
    base = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    headers = {"Content-Type": "application/json"}
    if key := os.getenv("LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {key}"
    body = encode(dict(model=os.environ["LLM_MODEL"], messages=messages, stream=False))
    request = urllib.request.Request(base + "/chat/completions", body.encode(), headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)["choices"][0]["message"]["content"]
    except urllib.error.HTTPError as exc:
        raise AgentError(f"模型服务返回 HTTP {exc.code}") from exc
    except (OSError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise AgentError("模型连接失败或响应结构异常") from exc


def main():
    parser = argparse.ArgumentParser(description="最小 Agent 交互终端")
    parser.add_argument("--user", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--db", default="agent.sqlite3")
    args = parser.parse_args()
    if not os.getenv("LLM_MODEL"):
        parser.error("请设置 LLM_MODEL 为模型服务提供的模型 ID")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    runtime = Runtime(args.db, model)
    print(f"用户 {args.user} · 窗口 {args.session} · 输入 /exit 退出")
    while True:
        try:
            line = input("你 > ")
            if line.strip() == "/exit":
                break
            print("Agent >", runtime.chat(args.user, args.session, line))
        except (EOFError, KeyboardInterrupt):
            break
        except (AgentError, sqlite3.Error) as exc:
            print("本轮失败 >", exc)


if __name__ == "__main__":
    main()
