"""Small expression language. Only literal, variable and listed operator nodes run."""

import ast, operator, re

OPS = {
    "==": operator.eq,
    "!=": operator.ne,
    "+": operator.add,
    "-": operator.sub,
    "<": operator.lt,
    ">": operator.gt,
    "<=": operator.le,
    ">=": operator.ge,
}
SYMBOLS = {
    ast.Eq: "==",
    ast.NotEq: "!=",
    ast.Add: "+",
    ast.Sub: "-",
    ast.Lt: "<",
    ast.Gt: ">",
    ast.LtE: "<=",
    ast.GtE: ">=",
}


def expression(node, variables):
    def run(n):
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.Name):
            if n.id.lower() in ("true", "false"):
                return n.id.lower() == "true"
            return variables[n.id]
        if isinstance(n, ast.BoolOp):
            return (all if isinstance(n.op, ast.And) else any)(run(x) for x in n.values)
        if isinstance(n, ast.UnaryOp):
            if isinstance(n.op, ast.Not):
                return not run(n.operand)
            if isinstance(n.op, ast.USub):
                return -run(n.operand)
        if isinstance(n, ast.BinOp):
            return OPS[SYMBOLS[type(n.op)]](run(n.left), run(n.right))
        if isinstance(n, ast.Compare):
            a = run(n.left)
            for op, right in zip(n.ops, n.comparators):
                b = run(right)
                if not OPS[SYMBOLS[type(op)]](a, b):
                    return False
                a = b
            return True
        raise ValueError("Unsupported expression")

    if isinstance(node, str):
        s = re.sub(
            r"""("[^"]*"|'[^']*')|\$|\bis not\b|\bis\b|\beq\b|\bgte\b|\blte\b|\bgt\b|\blt\b|\bneq\b|&&|\|\||!(?!=)""",
            lambda m: m[1]
            or {
                "$": "",
                "is not": "!=",
                "is": "==",
                "eq": "==",
                "neq": "!=",
                "gte": ">=",
                "lte": "<=",
                "gt": ">",
                "lt": "<",
                "&&": " and ",
                "||": " or ",
                "!": " not ",
            }[m[0]],
            node,
        )
        return run(ast.parse(s.strip(), mode="eval").body)
    if isinstance(node, list):
        node = {"op": node[0], "args": node[1:]}
    if not isinstance(node, dict):
        return node
    op = node.get("op") or node.get("type") or node.get("kind") or next(iter(node))
    if op in ("lit", "literal"):
        return node.get(
            "value", node.get("lit", node.get("v", node.get("args", [None])[0]))
        )
    if op == "var":
        return variables[
            node.get("name")
            or node.get("var")
            or node.get("value")
            or node.get("args", [None])[0]
        ]
    left = next(
        (
            node[k]
            for k in ("left", "lhs", "a", "expr", "arg", "operand", "value", "x")
            if k in node
        ),
        None,
    )
    right = next((node[k] for k in ("right", "rhs", "b", "y") if k in node), None)
    args = node.get("args", node.get(op, [left, right]))
    if not isinstance(args, list):
        args = [args]
    a = expression(args[0], variables)
    if op == "not":
        return not a
    if op == "and":
        return bool(a and expression(args[1], variables))
    if op == "or":
        return bool(a or expression(args[1], variables))
    return OPS[op](a, expression(args[1], variables))


def mutate(changes, variables):
    if not changes:
        return
    if isinstance(changes, str):
        changes = re.split("[,;\n]", changes)
    if isinstance(changes, dict):
        if any(k in changes for k in ("var", "name", "target")) and any(
            k in changes for k in ("op", "value", "expr")
        ):
            changes = [changes]
        else:
            variables.update(changes)
            return
    for item in changes:
        if isinstance(item, str):
            if not item.strip():
                continue
            match = re.fullmatch(r"\s*\$?(\w+)\s*(\+=|-=|=|to\b)\s*(.+)", item)
            if not match:
                raise ValueError("Invalid assignment " + item)
            key, op, rhs = match.groups()
        else:
            key = item.get("var") or item.get("name") or item.get("target")
            if not key:
                mutate(item, variables)
                continue
            op = item.get("op", "=")
            rhs = item.get("expr", item.get("value"))
        v = expression(rhs, variables)
        if op in ("=", "to"):
            variables[key] = v
        elif op in ("+=", "-="):
            variables[key] = OPS[op[0]](variables[key], v)
        else:
            raise ValueError("Unknown mutation")
