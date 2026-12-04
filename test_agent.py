import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import URLError

from agent_tools import default_registry
from main import model
from runtime import AgentError, Runtime, encode, parse


def tool(name, **args):
    return encode(dict(type="tool", name=name, arguments=args, decision_summary="执行操作"))


def final(answer):
    return encode(dict(type="final", answer=answer))


class AgentTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "test.sqlite3"
        self.responses, self.inputs = [], []
        self.agent = Runtime(self.path, self.reply)

    def reply(self, messages):
        self.inputs.append(json.loads(messages[1]["content"]))
        return self.responses.pop(0)

    def chat(self, text, *responses, user="A", session="1"):
        self.responses.extend(responses)
        return self.agent.chat(user, session, text)

    def test_chat_followup_and_resume(self):
        self.chat("我叫小李", final("你好，小李"))
        self.agent = Runtime(self.path, self.reply)
        self.assertEqual(self.chat("我叫什么？", final("小李")), "小李")
        last = self.inputs[-1]["recent"][0]
        self.assertEqual((last["user"], last["answer"]), ("我叫小李", "你好，小李"))

    def test_weather_todo_and_window_isolation(self):
        with self.assertLogs(level="INFO") as logs:
            self.chat("查上海天气并记待办", tool("weather", city="上海"),
                      tool("todo", action="add", text="带伞"), final("上海模拟天气小雨，已记下带伞"))
        self.assertIn("小雨", self.inputs[-1]["events"][0]["result"])
        self.assertIn("tool='todo'", logs.output[-1])
        self.chat("查周报格式并提醒我写周报", tool("search", query="周报"),
                  tool("todo", action="add", text="写周报"), final("已登记"), session="2")
        self.assertEqual(self.inputs[-1]["recent"], [])
        self.assertIn("下周计划", self.inputs[-1]["events"][0]["result"])
        for user, session, expected in [("A", "1", ["带伞"]), ("A", "2", ["写周报"]), ("B", "1", [])]:
            self.chat("刚才记了什么？", tool("todo", action="list"), final(str(expected)),
                      user=user, session=session)
            ctx = self.inputs[-1]
            self.assertEqual(json.loads(ctx["events"][0]["result"])["latest"], expected)
            if not expected:
                self.assertEqual(ctx["recent"], [])
            else:
                self.assertIn(expected[0], encode(ctx["recent"][0]["tools"]))

    def test_tool_errors_and_protocol_repair(self):
        self.chat("计算", "invalid", tool("fake"), tool("calculator", expression="1/0"),
                  tool("calculator", expression="(2+3)*4"), final("20"))
        events = self.inputs[-1]["events"]
        self.assertIn("protocol_error", events[0])
        self.assertIn("error", events[1])
        self.assertIn("error", events[2])
        self.assertEqual(json.loads(events[3]["result"]), {"value": 20})

    def test_step_limit_atomic_rollback(self):
        self.agent.max_steps = 2
        with self.assertRaises(AgentError):
            self.chat("记提醒", tool("todo", action="add", text="测试"), "bad")
        self.chat("查看", tool("todo", action="list"), final("空"))
        self.assertEqual(self.inputs[-1]["recent"], [])
        self.assertEqual(json.loads(self.inputs[-1]["events"][0]["result"])["latest"], [])

    def test_compaction_and_recent_followup(self):
        self.agent.history_budget = 500
        self.chat("项目叫海星", final("记下了"))
        self.chat("版本计划", final("测试" * 220))
        self.chat("哪天发布", final("周五"))
        self.chat("重复日期", final("周五"))
        ctx = self.inputs[-1]
        self.assertLessEqual(len(encode(ctx["recent"])), 500)
        self.assertLessEqual(len(ctx["summary"]), 250)
        self.assertIn("海星", ctx["summary"])
        self.assertEqual(ctx["recent"][-1]["answer"], "周五")

    def test_registry_and_bad_arguments(self):
        reg = default_registry()
        self.assertEqual(len(reg.catalog()), 4)
        with self.assertRaises(ValueError):
            reg.register(reg.tools["search"])
        for args in [{}, {"expression": 3}, {"expression": "1", "other": 2},
                     {"expression": "abs(-1)"}]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                reg.call("calculator", args, None, None)

    def test_parser_and_input_validation(self):
        self.assertEqual(parse(tool("weather", city="北京"))[1], "执行操作")
        for raw in ["[]", "null", '{"type":"final","answer":" "}', '{"type":"tool"}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                parse(raw)
        with self.assertRaises(AgentError):
            self.chat(" ")

    @patch.dict("os.environ", {"LLM_MODEL": "test"})
    @patch("urllib.request.urlopen", side_effect=URLError("offline"))
    def test_network_error(self, opener):
        with self.assertRaises(AgentError):
            model([])


if __name__ == "__main__":
    unittest.main()
