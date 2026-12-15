"""Build the app RPC contract from its whitelisted Python functions."""
import ast
import hashlib
import json
import re
from pathlib import Path

from university_communications.api_parameter_docs import FORMATS, field_details

PREFIX = "/api/method/university_communications."
PACKAGE = Path(__file__).resolve().parent
DEFAULT_METHODS = ("GET", "POST", "PUT", "DELETE")
TYPES = {"str": "string", "int": "integer", "float": "number", "bool": "boolean",
         "dict": "object", "list": "array", "none": "null"}
JSON_TYPES = {str: "string", bool: "boolean", int: "integer", float: "number", list: "array", dict: "object"}
FIELD_DIRECTIVE = re.compile(r"^:(param|type|example|choices|option) ([a-zA-Z_][a-zA-Z_0-9]*):\s*(.+)$")


def schema(annotation):
    if isinstance(annotation, ast.Constant) and isinstance(annotation.value, str):
        try:
            annotation = ast.parse(annotation.value, mode="eval").body
        except SyntaxError:
            return {}
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        return {"anyOf": [schema(annotation.left), schema(annotation.right)]}
    if isinstance(annotation, ast.Subscript):
        name = ast.unparse(annotation.value).split(".")[-1]
        if name == "Optional":
            return {"anyOf": [schema(annotation.slice), {"type": "null"}]}
        if name in ("list", "List", "Sequence"):
            return {"type": "array", "items": schema(annotation.slice)}
        annotation = annotation.value
    kind = TYPES.get(ast.unparse(annotation).split(".")[-1].lower()) if annotation else None
    if isinstance(annotation, ast.Constant) and annotation.value is None:
        kind = "null"
    return {"type": kind} if kind else {}


def discover(package=PACKAGE):
    for path in sorted(package.rglob("*.py")):
        relative = path.relative_to(package)
        if "tests" in relative.parts or path.name.startswith("test_"):
            continue
        module = relative.with_suffix("").parts
        if module[-1] == "__init__":
            module = module[:-1]
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source, filename=str(path))
        aliases = {"frappe.whitelist", "whitelist"}
        for statement in tree.body:
            if isinstance(statement, ast.Import):
                aliases.update(f"{item.asname or item.name}.whitelist" for item in statement.names if item.name == "frappe")
            if isinstance(statement, ast.ImportFrom) and statement.module == "frappe":
                aliases.update(item.asname or item.name for item in statement.names if item.name == "whitelist")
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                target = decorator.func if isinstance(decorator, ast.Call) else decorator
                if ast.unparse(target) not in aliases:
                    continue
                options = {keyword.arg: keyword.value for keyword in getattr(decorator, "keywords", [])}
                methods = options.get("methods")
                guest = options.get("allow_guest")
                if isinstance(decorator, ast.Call):
                    guest = guest or next(iter(decorator.args), None)
                name = ".".join((*module, node.name))
                try:
                    verbs = (ast.literal_eval(methods) or DEFAULT_METHODS) if methods else DEFAULT_METHODS
                    public = bool(ast.literal_eval(guest)) if guest else False
                except (ValueError, TypeError) as error:
                    raise ValueError(f"{name} must declare its whitelist options as literals") from error
                revision = hashlib.sha256(ast.dump(node).encode()).hexdigest()
                yield name, node, verbs, public, revision
                break


def request_docs(node):
    text = []
    fields = {}
    sample = {}
    for line in (ast.get_docstring(node) or "").splitlines():
        match = FIELD_DIRECTIVE.fullmatch(line.strip())
        if match:
            kind, name, value = match.groups()
            fields.setdefault(name, {})[kind] = json.loads(value) if kind in ("example", "choices") else value
        elif line.strip().startswith(":sample:"):
            sample = json.loads(line.strip().removeprefix(":sample:").strip())
        else:
            text.append(line)
    return "\n".join(text).strip(), fields, sample


def describe_field(operation, name, field, default, instructions):
    common = field_details(operation, name)
    example = instructions.get("example", common[1] if common else default)
    value_type = instructions.get("type") or (
        JSON_TYPES.get(type(example)) if "example" in instructions or common else None
    )
    if "type" in instructions or not field:
        field["type"] = value_type or JSON_TYPES.get(type(default), "string")
    # A new, unannotated parameter can still be tried as an ordinary text input.
    if example is None:
        example = {"integer": 1, "number": 1.5, "boolean": True, "array": [], "object": {}}.get(
            field.get("type"), f"example-{name.replace('_', '-')}"
        )
    if default is not None:
        if isinstance(default, str) and field.get("type") in ("array", "object"):
            try:
                default = json.loads(default)
            except ValueError:
                pass
        if not field.get("type") or JSON_TYPES.get(type(default)) == field["type"]:
            field["default"] = default
    if field.get("type") == "array" and "items" not in field:
        field["items"] = {"type": JSON_TYPES[type(example[0])]} if isinstance(example, list) and example else {}
    if name in FORMATS and field.get("type") == "string":
        field["format"] = FORMATS[name]
    field["description"] = (instructions.get("param") or instructions.get("option")
                            or (common[0] if common else f"Value for the {name.replace('_', ' ')} parameter."))
    if "choices" in instructions:
        field["enum"] = instructions["choices"]
    field["examples"] = [example]
    hint = example if isinstance(example, str) else json.dumps(example, ensure_ascii=False)
    hint = " ".join(hint.split())
    field["x-placeholder"] = "For example, " + (hint[:100] + "…" if len(hint) > 100 else hint)
    return field


def parameters(operation, node, instructions):
    args = node.args
    positional = [*args.posonlyargs, *args.args]
    defaults = [None] * (len(positional) - len(args.defaults)) + args.defaults
    for arg, default in zip([*positional, *args.kwonlyargs], [*defaults, *args.kw_defaults]):
        try:
            value = ast.literal_eval(default) if default is not None else None
        except (ValueError, TypeError):
            value = None
        field = describe_field(operation, arg.arg, schema(arg.annotation), value, instructions.get(arg.arg, {}))
        yield arg.arg, field, default is None
    if args.kwarg:
        for name, metadata in instructions.items():
            if "option" in metadata:
                yield name, describe_field(operation, name, {}, None, metadata), False


def example_request(fields, sample):
    values = {}
    for name, field, required in fields:
        if required:
            values[name] = field["examples"][0]
        elif field.get("default") not in (None, "", [], {}):
            values[name] = field["default"]
    values.update({name: sample[name] for name, _, _ in fields if name in sample})
    if fields and not values:
        name, field, _ = fields[0]
        values[name] = field["examples"][0]
    return values


def openapi(package=PACKAGE):
    paths = {}
    for name, node, methods, guest, revision in discover(package):
        docstring, instructions, sample = request_docs(node)
        fields = list(parameters(name, node, instructions))
        example = example_request(fields, sample)
        operation_name = name.replace(".", "_")
        operations = {}
        for http_method in methods:
            method = http_method.lower()
            result = schema(node.returns)
            entry = {
                "operationId": f"{operation_name}_{method}",
                "tags": [name.rpartition(".")[0] or "Workspace"],
                "summary": docstring.splitlines()[0] if docstring else node.name.replace("_", " ").capitalize(),
                "x-source-sha256": revision,
                "x-request-example": example,
                "responses": {"200": {"description": "Successful response", **(
                    {"content": {"application/json": {"schema": {"type": "object", "properties": {"message": result}}}}}
                    if result else {})}},
            }
            if docstring:
                entry["description"] = docstring
            if guest:
                entry["security"] = [{}]
            if method in ("get", "delete", "head"):
                if fields:
                    entry["parameters"] = [{"name": key, "in": "query", "required": required, "schema": spec,
                                            "description": spec["description"], "example": spec["examples"][0],
                                            **({"content": {"application/json": {"schema": spec, "example": spec["examples"][0]}}}
                                               if spec.get("type") in ("object", "array") else {})}
                                           for key, spec, required in fields]
                    for parameter in entry["parameters"]:
                        # Structured query values travel as one JSON-encoded value.
                        if "content" in parameter:
                            del parameter["schema"], parameter["example"]
                if node.args.kwarg:
                    entry["x-accepts-additional-parameters"] = True
            elif fields or node.args.kwarg:
                required = [key for key, _, needed in fields if needed]
                entry["requestBody"] = {
                    "required": bool(required),
                    "content": {"application/json": {"example": example, "schema": {
                        "type": "object", "properties": {key: spec for key, spec, _ in fields},
                        "required": required, "additionalProperties": bool(node.args.kwarg),
                    }}},
                }
            operations[method] = entry
        paths[PREFIX + name] = operations
    return {
        "openapi": "3.1.0",
        "info": {"title": "Admissions Connect Workspace API", "version": "1.0.0"},
        "paths": paths,
        "components": {"securitySchemes": {"session": {"type": "apiKey", "in": "cookie", "name": "sid"}}},
        "security": [{"session": []}],
    }
