"""Dashboard YAML/JSON conversion, validation, and transformation helper for Home Assistant.

Executed inside local Docker container (home-assistant-tests) to avoid host Python dependencies.
"""

import argparse
import json
import os
import sys
import yaml


class _LiteralStr(str):
    """Marker subclass so the YAML dumper renders this string in '|' block style."""


def _literal_str_representer(dumper, data):
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")


yaml.add_representer(_LiteralStr, _literal_str_representer)


def _mark_multiline_literals(obj):
    """Recursively wrap multi-line strings so they dump as readable '|' blocks
    instead of escaped single-line strings (matches this repo's existing YAML style
    for button_card_templates javascript/CSS/JS blocks)."""
    if isinstance(obj, dict):
        return {k: _mark_multiline_literals(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mark_multiline_literals(v) for v in obj]
    if isinstance(obj, str) and "\n" in obj:
        return _LiteralStr(obj)
    return obj


def resolve_path(data, path_str):
    """Resolve a dot-separated path in data (dicts and lists supported).
    
    Supports:
      - dict keys: 'button_card_templates.energy_flow_section'
      - list indices: 'views.0.cards.0'
      - list queries by path/title: 'views[path=home]' or 'views[path=energie]'
    
    Returns (resolved_obj, list_of_normalized_keys)
    """
    import re
    # Tokenize path by dot, but preserving bracket queries like views[path=home]
    # Simple parser:
    raw_tokens = path_str.split(".")
    tokens = []
    for rt in raw_tokens:
        m = re.match(r"^(\w+)\[([^\]]+)\]$", rt)
        if m:
            tokens.append(m.group(1))
            tokens.append(f"[{m.group(2)}]")
        else:
            tokens.append(rt)

    curr = data
    normalized_keys = []

    for t in tokens:
        if t.startswith("[") and t.endswith("]"):
            query = t[1:-1]
            if not isinstance(curr, list):
                raise ValueError(f"Cannot apply query '{t}' to non-list object of type {type(curr)}")
            
            # Check if query is [path=value] or [index]
            if "=" in query:
                q_key, q_val = query.split("=", 1)
                found_idx = None
                for idx, item in enumerate(curr):
                    if isinstance(item, dict) and str(item.get(q_key)) == q_val:
                        found_idx = idx
                        break
                if found_idx is None:
                    raise KeyError(f"No item in list matching '{query}'")
                curr = curr[found_idx]
                normalized_keys.append(found_idx)
            elif query.isdigit():
                idx = int(query)
                if idx >= len(curr):
                    raise IndexError(f"List index {idx} out of range (len={len(curr)})")
                curr = curr[idx]
                normalized_keys.append(idx)
            else:
                raise ValueError(f"Unsupported query format: '{query}'")
        elif isinstance(curr, dict) and t in curr:
            curr = curr[t]
            normalized_keys.append(t)
        elif isinstance(curr, list) and t.isdigit():
            idx = int(t)
            if idx >= len(curr):
                raise IndexError(f"List index {idx} out of range (len={len(curr)})")
            curr = curr[idx]
            normalized_keys.append(idx)
        else:
            raise KeyError(f"Path element '{t}' not found in current structure")

    return curr, normalized_keys


def format_config_path(keys):
    """Format keys into a Python config expression, e.g. config['views'][0]['cards'][0]"""
    expr = "config"
    for k in keys:
        if isinstance(k, int):
            expr += f"[{k}]"
        else:
            expr += f"[{json.dumps(k)}]"
    return expr


def cmd_from_json(args):
    """Convert a JSON dashboard config (e.g. from ha_config_get_dashboard) back to YAML."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        print(f"Error: root of JSON must be a mapping, got {type(data)}", file=sys.stderr)
        return 1

    converted = _mark_multiline_literals(data)
    output_path = args.output or args.file

    with open(output_path, "w", encoding="utf-8", newline="\n") as out:
        yaml.dump(
            converted,
            out,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
            width=100000,
        )
    print(f"Wrote YAML dashboard to {output_path}")
    return 0


def cmd_validate(args):
    """Validate dashboard YAML syntax and basic structure."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)
    except Exception as e:
        print(f"Validation failed (YAML syntax error): {e}", file=sys.stderr)
        return 1

    if not isinstance(data, dict):
        print(f"Validation failed: root must be a mapping, got {type(data)}", file=sys.stderr)
        return 1

    views = data.get("views", [])
    templates = data.get("button_card_templates", {})
    print(f"Validation successful: {file_path}")
    print(f"  Views count: {len(views)}")
    print(f"  button_card_templates count: {len(templates)}")
    if views:
        view_names = [v.get("path", v.get("title", f"view_{i}")) for i, v in enumerate(views)]
        print(f"  View paths: {', '.join(view_names)}")
    return 0


def cmd_to_json(args):
    """Convert YAML dashboard file (or a section) to JSON."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    target_path = args.section or getattr(args, "target", None)
    if target_path:
        try:
            output_obj, _ = resolve_path(data, target_path)
        except Exception as e:
            print(f"Error resolving section '{target_path}': {e}", file=sys.stderr)
            return 1
    else:
        output_obj = data

    json_str = json.dumps(output_obj, ensure_ascii=False, indent=2 if args.pretty else None)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as out:
            out.write(json_str)
        print(f"Exported JSON to {args.output}")
    else:
        print(json_str)
    return 0


def cmd_extract(args):
    """Extract a specific view, template, or custom path as JSON or YAML."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    target_path = None
    if args.view:
        # Check if view is int or string path
        if args.view.isdigit():
            target_path = f"views.{args.view}"
        else:
            target_path = f"views[path={args.view}]"
    elif args.template:
        target_path = f"button_card_templates.{args.template}"
    elif args.path:
        target_path = args.path
    else:
        print("Error: Specify --view <path_or_idx>, --template <name>, or --path <dot.path>", file=sys.stderr)
        return 1

    try:
        output_obj, _ = resolve_path(data, target_path)
    except Exception as e:
        print(f"Error extracting '{target_path}': {e}", file=sys.stderr)
        return 1

    if args.yaml:
        converted = _mark_multiline_literals(output_obj)
        output_str = yaml.dump(
            converted,
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
            width=100000,
        )
    else:
        output_str = json.dumps(output_obj, ensure_ascii=False, indent=2 if args.pretty else None)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as out:
            out.write(output_str)
        print(f"Extracted '{target_path}' to {args.output}")
    else:
        print(output_str)
    return 0


def cmd_build_transform(args):
    """Generate python_transform snippet for ha_config_set_dashboard (AST-safe, NO IMPORTS)."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    py_lines = []

    if args.full:
        # Full dashboard replacement without imports: assign directly to config
        py_lines.append(f"new_cfg = {repr(data)}")
        py_lines.append("config.clear()")
        py_lines.append("config.update(new_cfg)")
    elif args.view:
        view_path = f"views.{args.view}" if args.view.isdigit() else f"views[path={args.view}]"
        try:
            target_obj, keys = resolve_path(data, view_path)
            path_expr = format_config_path(keys)
            py_lines.append(f"{path_expr} = {repr(target_obj)}")
        except Exception as e:
            print(f"Error building transform for view '{args.view}': {e}", file=sys.stderr)
            return 1
    elif args.template:
        t_path = f"button_card_templates.{args.template}"
        try:
            target_obj, keys = resolve_path(data, t_path)
            path_expr = format_config_path(keys)
            py_lines.append(f"{path_expr} = {repr(target_obj)}")
        except Exception as e:
            print(f"Error building transform for template '{args.template}': {e}", file=sys.stderr)
            return 1
    elif args.sections:
        for sec in args.sections:
            try:
                target_obj, keys = resolve_path(data, sec)
                path_expr = format_config_path(keys)
                py_lines.append(f"{path_expr} = {repr(target_obj)}")
            except Exception as e:
                print(f"Error building transform for section '{sec}': {e}", file=sys.stderr)
                return 1
    else:
        print("Error: Specify --full, --view <path_or_idx>, --template <name>, or --sections [sec1 ...]", file=sys.stderr)
        return 1

    transform_code = "\n".join(py_lines)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as out:
            out.write(transform_code)
        print(f"Generated python_transform script at {args.output}")
    else:
        print(transform_code)
    return 0


def main():
    parser = argparse.ArgumentParser(description="Home Assistant Dashboard CLI tool")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # from-json
    fromjson_parser = subparsers.add_parser(
        "from-json",
        help="Convert a JSON dashboard config (e.g. ha_config_get_dashboard output) back to YAML",
    )
    fromjson_parser.add_argument("file", help="Path to JSON file containing the dashboard config")
    fromjson_parser.add_argument(
        "-o", "--output", help="Write YAML to this path",
    )

    # validate
    val_parser = subparsers.add_parser("validate", help="Validate YAML syntax and structure")
    val_parser.add_argument("file", help="Path to dashboard YAML file")

    # to-json
    json_parser = subparsers.add_parser("to-json", help="Convert YAML dashboard to JSON")
    json_parser.add_argument("file", help="Path to dashboard YAML file")
    json_parser.add_argument("--section", help="Optional dot-separated path (e.g. button_card_templates.energy_flow_section or views.0.cards.0)")
    json_parser.add_argument("--pretty", action="store_true", help="Pretty print JSON")
    json_parser.add_argument("-o", "--output", help="Write JSON to file")

    # extract
    ext_parser = subparsers.add_parser("extract", help="Extract a view, template, or custom path as JSON or YAML")
    ext_parser.add_argument("file", help="Path to dashboard YAML file")
    ext_parser.add_argument("--view", help="View path or index (e.g. home, energie, 0)")
    ext_parser.add_argument("--template", help="button_card_template name")
    ext_parser.add_argument("--path", help="Direct dot-separated path")
    ext_parser.add_argument("--pretty", action="store_true", help="Pretty print JSON")
    ext_parser.add_argument("--yaml", action="store_true", help="Output as YAML instead of JSON")
    ext_parser.add_argument("-o", "--output", help="Write output to file")

    # build-transform
    trans_parser = subparsers.add_parser("build-transform", help="Generate AST-safe python_transform snippet for ha_config_set_dashboard")
    trans_parser.add_argument("file", help="Path to dashboard YAML file")
    trans_parser.add_argument("--full", action="store_true", help="Generate code for full dashboard replacement")
    trans_parser.add_argument("--view", help="View path or index to update (e.g. home, energie, 0)")
    trans_parser.add_argument("--template", help="button_card_template name to update")
    trans_parser.add_argument("--sections", nargs="+", help="One or more dot paths to update (e.g. views.0.cards.0.custom_fields.main.card.cards.6)")
    trans_parser.add_argument("-o", "--output", help="Write transform code to file")

    args = parser.parse_args()

    if args.command == "from-json":
        sys.exit(cmd_from_json(args))
    elif args.command == "validate":
        sys.exit(cmd_validate(args))
    elif args.command == "to-json":
        sys.exit(cmd_to_json(args))
    elif args.command == "extract":
        sys.exit(cmd_extract(args))
    elif args.command == "build-transform":
        sys.exit(cmd_build_transform(args))


if __name__ == "__main__":
    main()
