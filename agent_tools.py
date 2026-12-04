import ast
import math
import operator
from dataclasses import dataclass


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict
    run: object


class Registry:
    """The supported JSON Schema subset is a closed object with string fields."""

    def __init__(self):
        self.tools = {}

    def register(self, tool):
        if tool.name in self.tools:
            raise ValueError("重复工具名")
        self.tools[tool.name] = tool

    def catalog(self):
        return [dict(name=t.name, description=t.description, parameters=t.schema)
                for t in self.tools.values()]

    def call(self, name, args, db, key):
        if name not in self.tools:
            raise ValueError("未知工具")
        tool = self.tools[name]
        props = tool.schema["properties"]
        if not isinstance(args, dict) or args.keys() - props.keys():
            raise ValueError("工具参数格式错误或包含未知字段")
        if set(tool.schema["required"]) - args.keys():
            raise ValueError("缺少工具参数")
        for k, v in args.items():
            if not isinstance(v, str) or not v.strip() or len(v) > props[k]["maxLength"]:
                raise ValueError(f"参数 {k} 需要有效字符串")
            if "enum" in props[k] and v not in props[k]["enum"]:
                raise ValueError(f"参数 {k} 不在允许范围")
        return tool.run(args, db, key)


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.UAdd: operator.pos, ast.USub: operator.neg}


def calculate(args, db, key):
    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = node.value
        elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
            value = OPS[type(node.op)](visit(node.left), visit(node.right))
        elif isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
            value = OPS[type(node.op)](visit(node.operand))
        else:
            raise ValueError("仅支持数字、括号和加减乘除")
        if abs(value) > 10**100 or not math.isfinite(value):
            raise ValueError("数值超出范围")
        return value

    tree = ast.parse(args["expression"].strip(), mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 100:
        raise ValueError("算式过长")
    return {"value": visit(tree.body)}


def search(args, db, key):
    docs = ["周报应包含本周进展、风险和下周计划。", "会议纪要应包含决议、负责人和截止日期。"]
    return {"source": "本地模拟资料库", "hits": [d for d in docs if args["query"] in d]}


def weather(args, db, key):
    data = {"北京": "晴，18°C", "上海": "小雨，21°C", "杭州": "多云，20°C"}
    city = args["city"].removesuffix("市")
    return {"source": "模拟天气", "city": city, "forecast": data.get(city, "无样例数据")}


def todo(args, db, key):
    if args["action"] == "add":
        if "text" not in args:
            raise ValueError("添加待办需要 text")
        db.execute("INSERT INTO todos(user, session, item) VALUES(?,?,?)", (*key, args["text"]))
        return {"added": args["text"]}
    rows = db.execute("SELECT item FROM todos WHERE user=? AND session=? ORDER BY rowid DESC LIMIT 21", key)
    items = [r[0] for r in rows]
    return {"latest": items[:20], "has_more": len(items) > 20}


def default_registry():
    registry = Registry()
    string = {"type": "string", "minLength": 1, "maxLength": 160}
    def add(fn, name, desc, props, required):
        registry.register(Tool(name, desc, {"type": "object", "properties": props,
                               "required": required, "additionalProperties": False}, fn))
    add(calculate, "calculator", "计算四则运算表达式", {"expression": string}, ["expression"])
    add(search, "search", "按短关键词检索模拟资料，如周报、会议", {"query": string}, ["query"])
    add(weather, "weather", "查询北京、上海、杭州的模拟天气", {"city": string}, ["city"])
    add(todo, "todo", "新增当前窗口待办（add 需要 text）或列出最近20条",
        {"action": {**string, "enum": ["add", "list"]}, "text": string}, ["action"])
    return registry
