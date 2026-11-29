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
      - dict keys: 'button_card_templates.emhass_status_button'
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


def _ascii_repr(obj):
    """Serialize object into a safe Python literal expression where non-ASCII characters
    are escaped as \\uXXXX. AST-safe without imports.
    """
    # json.dumps with ensure_ascii=True followed by parsing booleans/nulls in python repr
    # Or recursive representation:
    if isinstance(obj, dict):
        items = []
        for k, v in obj.items():
            k_repr = json.dumps(str(k), ensure_ascii=True)
            v_repr = _ascii_repr(v)
            items.append(f"{k_repr}: {v_repr}")
        return "{" + ", ".join(items) + "}"
    elif isinstance(obj, list):
        items = [_ascii_repr(x) for x in obj]
        return "[" + ", ".join(items) + "]"
    elif isinstance(obj, str):
        return json.dumps(obj, ensure_ascii=True)
    elif isinstance(obj, bool):
        return "True" if obj else "False"
    elif obj is None:
        return "None"
    elif isinstance(obj, (int, float)):
        return repr(obj)
    else:
        return json.dumps(str(obj), ensure_ascii=True)


def cmd_validate(args):
    """Validate dashboard YAML syntax, structure, and check for duplicate popup hashes."""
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

    # Check for duplicate popup hashes across all views
    popups_found = {}  # hash -> list of (view_idx, view_name)
    duplicate_errors = []

    def scan_for_popups(obj, view_idx, view_name):
        if isinstance(obj, dict):
            if obj.get("card_type") == "pop-up" and "hash" in obj:
                h = obj["hash"]
                popups_found.setdefault(h, []).append((view_idx, view_name))
            for v in obj.values():
                scan_for_popups(v, view_idx, view_name)
        elif isinstance(obj, list):
            for item in obj:
                scan_for_popups(item, view_idx, view_name)

    for i, v in enumerate(views):
        v_name = v.get("path", v.get("title", f"view_{i}"))
        scan_for_popups(v, i, v_name)

    for h, occurrences in popups_found.items():
        if len(occurrences) > 1:
            locs = ", ".join([f"View {idx} ({name})" for idx, name in occurrences])
            duplicate_errors.append(f"Duplicate popup hash '{h}' found in: {locs}")

    if duplicate_errors:
        print("\nWARNING / VALIDATION ISSUE: Duplicate popups detected!", file=sys.stderr)
        for err in duplicate_errors:
            print(f"  - {err}", file=sys.stderr)
        if args.strict:
            return 1
    else:
        print(f"  Pop-up hashes scanned: {len(popups_found)} unique (no duplicates)")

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
        py_lines.append(f"new_cfg = {_ascii_repr(data)}")
        py_lines.append("config.clear()")
        py_lines.append("config.update(new_cfg)")
    elif args.view:
        view_path = f"views.{args.view}" if args.view.isdigit() else f"views[path={args.view}]"
        try:
            target_obj, keys = resolve_path(data, view_path)
            path_expr = format_config_path(keys)
            py_lines.append(f"{path_expr} = {_ascii_repr(target_obj)}")
        except Exception as e:
            print(f"Error building transform for view '{args.view}': {e}", file=sys.stderr)
            return 1
    elif args.template:
        t_path = f"button_card_templates.{args.template}"
        try:
            target_obj, keys = resolve_path(data, t_path)
            path_expr = format_config_path(keys)
            py_lines.append(f"{path_expr} = {_ascii_repr(target_obj)}")
        except Exception as e:
            print(f"Error building transform for template '{args.template}': {e}", file=sys.stderr)
            return 1
    elif args.sections:
        for sec in args.sections:
            try:
                target_obj, keys = resolve_path(data, sec)
                path_expr = format_config_path(keys)
                py_lines.append(f"{path_expr} = {_ascii_repr(target_obj)}")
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


def cmd_diff(args):
    """Compare local Git YAML dashboard with live Home Assistant JSON export."""
    local_path = args.file
    live_path = args.live_json

    if not os.path.exists(local_path):
        print(f"Error: Local file not found at {local_path}", file=sys.stderr)
        return 1
    if not os.path.exists(live_path):
        print(f"Error: Live JSON file not found at {live_path}", file=sys.stderr)
        return 1

    try:
        with open(local_path, "r", encoding="utf-8") as f:
            local_data = yaml.safe_load(f)
    except Exception as e:
        print(f"Error reading local YAML: {e}", file=sys.stderr)
        return 1

    try:
        with open(live_path, "r", encoding="utf-8") as f:
            live_raw = json.load(f)
            # If exported from ha_config_get_dashboard, it may wrap config inside a "config" key
            live_data = live_raw.get("config", live_raw)
    except Exception as e:
        print(f"Error reading live JSON: {e}", file=sys.stderr)
        return 1

    diffs = []

    # 1. Compare top-level keys
    local_keys = set(local_data.keys())
    live_keys = set(live_data.keys())
    for k in local_keys - live_keys:
        diffs.append(f"Root key missing in Live HA: {k}")
    for k in live_keys - local_keys:
        diffs.append(f"Root key extra in Live HA: {k}")

    # 2. Compare Views
    local_views = local_data.get("views", [])
    live_views = live_data.get("views", [])
    if len(local_views) != len(live_views):
        diffs.append(f"View count mismatch: Local has {len(local_views)}, Live HA has {len(live_views)}")

    local_view_map = {v.get("path", f"idx_{i}"): v for i, v in enumerate(local_views)}
    live_view_map = {v.get("path", f"idx_{i}"): v for i, v in enumerate(live_views)}

    for path, l_view in local_view_map.items():
        if path not in live_view_map:
            diffs.append(f"View '{path}' missing in Live HA")
            continue
        r_view = live_view_map[path]

        # Scan and compare popups inside view
        def get_popups(obj):
            found = []
            if isinstance(obj, dict):
                if obj.get("card_type") == "pop-up":
                    found.append(obj.get("hash", "unknown"))
                for v in obj.values():
                    found.extend(get_popups(v))
            elif isinstance(obj, list):
                for x in obj:
                    found.extend(get_popups(x))
            return found

        local_popups = get_popups(l_view)
        live_popups = get_popups(r_view)
        if local_popups != live_popups:
            diffs.append(f"Pop-ups mismatch in view '{path}': Local={local_popups} vs Live={live_popups}")

    for path in live_view_map:
        if path not in local_view_map:
            diffs.append(f"View '{path}' extra in Live HA")

    # 3. Compare button_card_templates count & keys
    local_tmpls = local_data.get("button_card_templates", {})
    live_tmpls = live_data.get("button_card_templates", {})
    tmpl_diff_missing = set(local_tmpls.keys()) - set(live_tmpls.keys())
    tmpl_diff_extra = set(live_tmpls.keys()) - set(local_tmpls.keys())
    for t in tmpl_diff_missing:
        diffs.append(f"button_card_template missing in Live HA: {t}")
    for t in tmpl_diff_extra:
        diffs.append(f"button_card_template extra in Live HA: {t}")

    # Output results
    if not diffs:
        print("Diff check OK: Local Git file and Live HA configuration are structurally in sync!")
        return 0
    else:
        print(f"Diff check found {len(diffs)} difference(s):", file=sys.stderr)
        for d in diffs:
            print(f"  - {d}", file=sys.stderr)
        return 1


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
    val_parser.add_argument("--strict", action="store_true", help="Fail with non-zero exit code on warnings (e.g. duplicate popups)")

    # diff
    diff_parser = subparsers.add_parser("diff", help="Compare local Git YAML dashboard with live Home Assistant JSON export")
    diff_parser.add_argument("file", help="Path to dashboard YAML file")
    diff_parser.add_argument("--live-json", required=True, help="Path to live Home Assistant JSON export (from ha_config_get_dashboard)")

    # to-json
    json_parser = subparsers.add_parser("to-json", help="Convert YAML dashboard to JSON")
    json_parser.add_argument("file", help="Path to dashboard YAML file")
    json_parser.add_argument("--section", help="Optional dot-separated path (e.g. button_card_templates.emhass_status_button or views.0.cards.0)")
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
    elif args.command == "diff":
        sys.exit(cmd_diff(args))
    elif args.command == "to-json":
        sys.exit(cmd_to_json(args))
    elif args.command == "extract":
        sys.exit(cmd_extract(args))
    elif args.command == "build-transform":
        sys.exit(cmd_build_transform(args))


if __name__ == "__main__":
    main()
