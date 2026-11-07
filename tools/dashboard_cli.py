"""Dashboard YAML/JSON conversion, validation, and transformation helper for Home Assistant.

Executed inside local Docker container (home-assistant-tests) to avoid host Python dependencies.
"""

import argparse
import base64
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


def cmd_from_json(args):
    """Convert a JSON dashboard config (e.g. from ha_config_get_dashboard) back to YAML.

    Intended to close the loop after live edits via ha_config_set_dashboard
    (python_transform): fetch the updated config as JSON, then sync it back into the
    git-tracked YAML source of truth with this command.
    """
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
    """Convert YAML dashboard file to JSON."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if args.section:
        parts = args.section.split(".")
        curr = data
        for p in parts:
            if isinstance(curr, dict) and p in curr:
                curr = curr[p]
            else:
                print(f"Error: Section '{args.section}' not found at key '{p}'", file=sys.stderr)
                return 1
        output_obj = curr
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


def cmd_build_transform(args):
    """Generate python_transform snippet for ha_config_set_dashboard."""
    file_path = args.file
    if not os.path.exists(file_path):
        print(f"Error: File not found at {file_path}", file=sys.stderr)
        return 1

    with open(file_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    py_lines = ["import json, base64"]

    if args.full:
        # Full dashboard replacement
        b64 = base64.b64encode(json.dumps(data, ensure_ascii=False).encode("utf-8")).decode("ascii")
        py_lines.append(f"new_cfg = json.loads(base64.b64decode('{b64}').decode('utf-8'))")
        py_lines.append("config.clear()")
        py_lines.append("config.update(new_cfg)")
    elif args.sections:
        # Selected sections, e.g. "button_card_templates.energy_flow_section"
        for sec in args.sections:
            parts = sec.split(".")
            curr = data
            for p in parts:
                if isinstance(curr, dict) and p in curr:
                    curr = curr[p]
                elif isinstance(curr, list) and p.isdigit() and int(p) < len(curr):
                    curr = curr[int(p)]
                else:
                    print(f"Error: Section '{sec}' not found in {file_path}", file=sys.stderr)
                    return 1

            b64_val = base64.b64encode(json.dumps(curr, ensure_ascii=False).encode("utf-8")).decode("ascii")

            # Construct target path expression for config, e.g. config["button_card_templates"]["energy_flow_section"]
            path_expr = "config"
            for p in parts:
                if p.isdigit():
                    path_expr += f"[{p}]"
                else:
                    path_expr += f"[{json.dumps(p)}]"

            py_lines.append(f"{path_expr} = json.loads(base64.b64decode('{b64_val}').decode('utf-8'))")
    else:
        print("Error: Specify either --full or --sections [sec1 sec2 ...]", file=sys.stderr)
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
        "-o", "--output", help="Write YAML to this path (defaults to overwriting --file's YAML sibling... "
        "actually overwrites the given file's path unless specified; pass the target .yaml explicitly)",
    )

    # validate
    val_parser = subparsers.add_parser("validate", help="Validate YAML syntax and structure")
    val_parser.add_argument("file", help="Path to dashboard YAML file")


    # to-json
    json_parser = subparsers.add_parser("to-json", help="Convert YAML dashboard to JSON")
    json_parser.add_argument("file", help="Path to dashboard YAML file")
    json_parser.add_argument("--section", help="Optional dot-separated path (e.g. button_card_templates.energy_flow_section)")
    json_parser.add_argument("--pretty", action="store_true", help="Pretty print JSON")
    json_parser.add_argument("-o", "--output", help="Write JSON to file")

    # build-transform
    trans_parser = subparsers.add_parser("build-transform", help="Generate python_transform snippet for ha_config_set_dashboard")
    trans_parser.add_argument("file", help="Path to dashboard YAML file")
    trans_parser.add_argument("--full", action="store_true", help="Generate code for full dashboard replacement")
    trans_parser.add_argument("--sections", nargs="+", help="One or more sections to update (e.g. button_card_templates.energy_flow_section)")
    trans_parser.add_argument("-o", "--output", help="Write transform code to file")

    args = parser.parse_args()

    if args.command == "from-json":
        sys.exit(cmd_from_json(args))
    elif args.command == "validate":
        sys.exit(cmd_validate(args))

    elif args.command == "to-json":
        sys.exit(cmd_to_json(args))
    elif args.command == "build-transform":
        sys.exit(cmd_build_transform(args))


if __name__ == "__main__":
    main()
