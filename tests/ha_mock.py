import yaml
import json
import math
import jinja2
import datetime
import os
import pickle
import re
from ast import literal_eval

class SafeLoaderIgnoreUnknown(yaml.SafeLoader):
    """Loads blueprints, !input references become {"!input": name}."""

SafeLoaderIgnoreUnknown.add_constructor(
    '!input', lambda loader, node: {"!input": loader.construct_scalar(node)}
)

# Pickled parse results per (absolute path, loader class). Loader classes must be defined
# at module level, a class created inside a function would never hit the cache.
_YAML_CACHE = {}

def load_yaml(path, loader=yaml.SafeLoader):
    """Parses a YAML file once per test run and returns an independent copy on every call."""
    key = (os.path.abspath(path), loader)
    if key not in _YAML_CACHE:
        with open(path, 'r', encoding='utf-8') as f:
            _YAML_CACHE[key] = pickle.dumps(yaml.load(f, Loader=loader))
    return pickle.loads(_YAML_CACHE[key])

@jinja2.pass_context
def _finalize_at_runtime(context, value):
    """
    Returns every output value unchanged. optimized=False alone still evaluates constant
    output expressions at compile time, a finalize function that needs the context does not.
    """
    return value

class CachingEnvironment(jinja2.Environment):
    """
    Shares the compiled template code between all instances. Templates and rendered results
    are not cached, because globals and filters are bound to the mock data of one test.
    All instances must use the same extensions and syntax options, optimized=False and
    finalize=_finalize_at_runtime, otherwise Jinja evaluates constant expressions at compile
    time and caches their values.
    """
    _code_cache = {}

    def compile(self, source, name=None, filename=None, raw=False, defer_init=False):
        if raw or not isinstance(source, str):
            return super().compile(source, name, filename, raw, defer_init)
        key = (source, name, filename, defer_init)
        if key not in self._code_cache:
            self._code_cache[key] = super().compile(source, name, filename, raw, defer_init)
        return self._code_cache[key]

# Same pattern as in Home Assistant's native template result parsing
_IS_NUMERIC = re.compile(r"^[+-]?(?!0\d)\d*(?:\.\d*)?$")

def parse_numeric_result(rendered):
    """Returns a rendered canonical number as int/float, like Home Assistant's Template._parse_result."""
    stripped = rendered.strip()
    if _IS_NUMERIC.match(stripped):
        try:
            return literal_eval(stripped)
        except (ValueError, SyntaxError):
            pass
    return rendered

class StateObj:
    def __init__(self, data):
        self.state = data.get("state", "unknown")
        self.attributes = data.get("attributes", {})
        # Mocking .context.user_id
        context_data = data.get("context", {})
        self.context = type('obj', (object,), {'user_id': context_data.get('user_id')})
        self.last_changed = data.get("last_changed", "2026-03-14T10:00:00+01:00")
        self.entity_id = data.get("entity_id", "unknown")
    def __str__(self): return self.state

class HomeAssistantMockEnv:
    def __init__(self, mock_data):
        self.mock_data = mock_data

        # Configure Jinja2 environment with custom HA functions
        self.env = CachingEnvironment(
            extensions=['jinja2.ext.loopcontrols', 'jinja2.ext.do'],
            undefined=jinja2.Undefined, # Default is strict enough, but let's make it explicit or use a more lenient one
            optimized=False,
            finalize=_finalize_at_runtime
        )
        self.env.globals['now'] = self.mock_now
        self.env.globals['states'] = self.mock_states_func()
        self.env.globals['state_attr'] = self.mock_state_attr
        self.env.globals['is_state'] = self.mock_is_state
        self.env.globals['timedelta'] = datetime.timedelta
        
        # Add basic math filters needed by templates (if any)
        self.env.filters['int'] = self.filter_int
        self.env.filters['float'] = self.filter_float
        self.env.filters['string'] = str
        self.env.filters['lower'] = lambda x: str(x).lower()
        self.env.filters['bool'] = self.filter_bool
        self.env.filters['default'] = self.filter_default
        self.env.filters['min'] = lambda x: min(x)
        self.env.filters['max'] = lambda x: max(x)
        self.env.filters['length'] = len
        self.env.filters['list'] = list
        self.env.filters['regex_findall_index'] = self.filter_regex_findall_index
        
        # Add HA specific filters
        self.env.filters['from_json'] = self.filter_from_json
        self.env.filters['to_json'] = self.filter_to_json
        self.env.filters['as_datetime'] = self.filter_as_datetime
        self.env.filters['as_local'] = self.filter_as_local
        self.env.filters['as_timestamp'] = self.filter_as_timestamp
        self.env.filters['combine'] = self.filter_combine
        # HA also offers states() as a filter, e.g. for entity_list | map('states')
        self.env.filters['states'] = lambda entity_id: self.env.globals['states'](entity_id)

        # Also map HA functions that can be called globally
        self.env.globals['as_timestamp'] = self.filter_as_timestamp
        self.env.globals['as_datetime'] = self.filter_as_datetime
        self.env.globals['as_local'] = self.filter_as_local

        # For state.person | selectattr ... logic
        self.env.filters['selectattr'] = self.filter_selectattr

        # has_value / is_number globals and filters
        self.env.globals['has_value'] = self.mock_has_value
        self.env.globals['is_number'] = self.filter_is_number
        self.env.filters['is_number'] = self.filter_is_number
        self.env.globals['expand'] = self.mock_expand

        # HA offers average() as filter and global
        self.env.filters['average'] = self.filter_average
        self.env.globals['average'] = self.filter_average

    def filter_average(self, *args, default=None):
        values = args[0] if len(args) == 1 and not isinstance(args[0], (int, float)) else args
        values = list(values)
        if not values:
            if default is None:
                raise ValueError("average of an empty list without default")
            return default
        return sum(float(v) for v in values) / len(values)

    def mock_now(self):
        return datetime.datetime.fromisoformat(self.mock_data["now"])

    def mock_states_func(self):
        class StatesDict(dict):
            def __getitem__(self, key):
                if key in self:
                    return super().__getitem__(key)
                return StateObj({"entity_id": str(key), "state": "unknown"})

            def __call__(self, entity_id):
                return str(self[entity_id].state)
            
            def __getattr__(self, name):
                # Simulates states.domain access, e.g., states.person
                parts = name.split(".")
                if len(parts) == 1:
                    domain = parts[0]
                    # return list of entity state objects for that domain
                    entities = []
                    for k, v in self.items():
                        if k.startswith(f"{domain}."):
                            entities.append(v)
                    return entities
                # Handle cases like states.light.kitchen
                return self.get(name, StateObj({"entity_id": name, "state": "unknown"}))

        states = StatesDict()
        for k, v in self.mock_data.get("states", {}).items():
            if isinstance(v, dict):
                states[k] = StateObj({"entity_id": k, **v})
            else:
                states[k] = StateObj({"entity_id": k, "state": v})
        
        return states

    def mock_state_attr(self, entity_id, attr_name):
        state = self.mock_data.get("states", {}).get(entity_id, {})
        if isinstance(state, dict):
            return state.get("attributes", {}).get(attr_name, None)
        return None
    
    def mock_is_state(self, entity_id, state_val):
        curr = self.mock_states_func()(entity_id)
        return str(curr) == str(state_val)

    def mock_has_value(self, entity_id):
        val = self.mock_states_func()(entity_id)
        return val not in ("unknown", "unavailable", None, "")

    def mock_expand(self, *entities):
        expanded = []
        states_dict = self.mock_states_func()
        for entity in entities:
            if isinstance(entity, str):
                expanded.append(states_dict[entity])
            elif isinstance(entity, (list, set, tuple)):
                for e in entity:
                    if isinstance(e, str):
                        expanded.append(states_dict[e])
                    else:
                        expanded.append(e)
            else:
                expanded.append(entity)
        return expanded

    def mock_timestamp_now(self):
        return self.mock_now().timestamp()
    
    # --- Filters ---
    def filter_int(self, value, default=0):
        if isinstance(value, jinja2.Undefined): return default
        try:
            return int(float(value)) if value else default
        except (ValueError, TypeError):
            return default

    def filter_float(self, value, default=0.0):
        if isinstance(value, jinja2.Undefined): return default
        try:
            return float(value) if value is not None else default
        except (ValueError, TypeError):
            return default

    def filter_is_number(self, value):
        if value is None or isinstance(value, (bool, jinja2.Undefined)):
            return False
        try:
            num = float(value)
        except (ValueError, TypeError):
            return False
        return math.isfinite(num)
    
    def filter_bool(self, value, default=False):
        if isinstance(value, jinja2.Undefined): return default
        val_str = str(value).strip().lower()
        if val_str in ("true", "1", "yes", "on"):
            return True
        if val_str in ("false", "0", "no", "off", "none"):
            return False
        return bool(value)

    def filter_default(self, value, default_val, boolean=False):
        if boolean:
            if not value:
                return default_val
        if value is None or (isinstance(value, jinja2.Undefined)) or value == "":
            return default_val
        return value

    def filter_from_json(self, value, default=None):
        if isinstance(value, (dict, list)):
            return self._wrap_json(value)
        if value is None or isinstance(value, jinja2.Undefined) or str(value).strip() == "":
            return self._wrap_json(default or {})
        try:
            val_str = str(value)
            if not isinstance(val_str, str):
                return self._wrap_json(value)
            return self._wrap_json(json.loads(val_str))
        except (json.JSONDecodeError, ValueError):
            return self._wrap_json(default or {})

    def _wrap_json(self, data):
        """Wraps dicts in a proxy that returns Undefined for missing keys, like HA."""
        if isinstance(data, dict):
            class SafeDict(dict):
                def __getitem__(self, key):
                    if key in self:
                        val = super().__getitem__(key)
                        if isinstance(val, (dict, list)):
                             return SafeDict(val) if isinstance(val, dict) else [SafeDict(x) if isinstance(x, dict) else x for x in val]
                        return val
                    return jinja2.Undefined(name=key)
                def get(self, key, default=None):
                    val = super().get(key, default)
                    if isinstance(val, (dict, list)):
                        return SafeDict(val) if isinstance(val, dict) else [SafeDict(x) if isinstance(x, dict) else x for x in val]
                    return val
            return SafeDict(data)
        elif isinstance(data, list):
            return [self._wrap_json(x) for x in data]
        return data

    def filter_to_json(self, value):
        try:
            return json.dumps(value, separators=(',', ':'))
        except TypeError as e:
            raise TypeError(f"Serialization failed for: {value}. Original error: {e}") from e

    def filter_as_datetime(self, value, default=None):
        parsed = self._parse_datetime(value)
        return parsed if parsed is not None else default

    def _parse_datetime(self, value):
        if value is None or isinstance(value, jinja2.Undefined):
            return None
        if isinstance(value, datetime.datetime):
            return value
        if isinstance(value, (int, float)):
            return datetime.datetime.fromtimestamp(float(value), tz=datetime.timezone.utc)
        if not value or str(value).strip() == "":
            return None
        try:
            val_str = str(value).replace("Z", "+00:00")
            # Handle standard ISO formats
            return datetime.datetime.fromisoformat(val_str)
        except ValueError:
            # Try some common date formats if isoformat fails
            for fmt in ("%Y-%m-%d %H:%M:%S%z", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
                try:
                    return datetime.datetime.strptime(val_str, fmt)
                except ValueError:
                    continue
            return None

    def filter_as_local(self, value):
        if value is None or isinstance(value, datetime.datetime) is False:
            return value
        from zoneinfo import ZoneInfo
        local_tz = ZoneInfo("Europe/Berlin")
        if value.tzinfo is None:
            return value.replace(tzinfo=local_tz)
        return value.astimezone(local_tz)

    def filter_as_timestamp(self, value, default=0):
        if value is None or isinstance(value, jinja2.Undefined):
            return default
        if isinstance(value, (int, float)):
            return float(value)
        dt = self.filter_as_datetime(value)
        if dt:
            return dt.timestamp()
        return default

    def filter_combine(self, dict1, dict2):
        if not isinstance(dict1, dict): dict1 = {}
        if not isinstance(dict2, dict): dict2 = {}
        res = dict1.copy()
        res.update(dict2)
        return res
    
    def filter_selectattr(self, context, attribute_path, operator, test_value):
        if not isinstance(context, list):
            return context
        
        result = []
        parts = attribute_path.split('.')
        
        for item in context:
            val = item
            try:
                for part in parts:
                    if isinstance(val, dict):
                        val = val.get(part)
                    else:
                        val = getattr(val, part)
            except Exception:
                val = None
                
            if operator == 'eq':
                if val == test_value:
                    result.append(item)
            elif operator == 'ne':
                 if val != test_value:
                    result.append(item)
        return result

    def filter_regex_findall_index(self, value, pattern, index=0):
        import re
        matches = re.findall(pattern, str(value))
        try:
            return matches[index]
        except (IndexError, TypeError):
            return ""

def load_example_inputs(example_path):
    data = load_yaml(example_path)
    return data.get('use_blueprint', {}).get('input', {})

def load_blueprint_and_render_variables(blueprint_path, mock_data):
    blueprint_data = load_yaml(blueprint_path, SafeLoaderIgnoreUnknown)

    # Extract defaults from blueprint inputs (recursively find all inputs)
    def extract_inputs(input_schema):
        inputs = {}
        for k, v in input_schema.items():
            if isinstance(v, dict):
                if "default" in v:
                    inputs[k] = v["default"]
                elif "input" in v and isinstance(v["input"], dict):
                    # Recurse into nested inputs
                    inputs.update(extract_inputs(v["input"]))
                elif "selector" in v:
                    # It's an input without a default
                    inputs[k] = ""
        return inputs

    blueprint_inputs_schema = blueprint_data.get("blueprint", {}).get("input", {})
    input_defaults = extract_inputs(blueprint_inputs_schema)

    env_wrapper = HomeAssistantMockEnv(mock_data)
    env = env_wrapper.env
    
    # Pre-render inputs if they are templates, merging provided inputs with defaults
    all_inputs = {**input_defaults, **mock_data.get("inputs", {})}
    rendered_inputs = {}
    for k, v in all_inputs.items():
        if isinstance(v, str) and ("{{" in v or "{%" in v):
            try:
                template = env.from_string(v)
                rendered_inputs[k] = template.render()
            except Exception:
                rendered_inputs[k] = v
        else:
            rendered_inputs[k] = v

    # Separate top-level variables and action variables
    top_level_vars = blueprint_data.get('variables', {})
    actions_block = blueprint_data.get('actions', [])

    # 1. Resolve top-level variables
    resolved_vars = {}
    context_vars = {
        "trigger": mock_data.get("trigger", {}),
        "this": {"entity_id": "automation.test_automation"}
    }
    
    # helper to render a value
    def render_val(name, val, current_vars):
        if isinstance(val, dict) and "!input" in val:
            input_name = val["!input"]
            value = rendered_inputs.get(input_name, "")
            raw = all_inputs.get(input_name)
            # Only templated inputs are parsed, a literal string such as "0.35" stays a string
            if isinstance(raw, str) and ("{{" in raw or "{%" in raw):
                return parse_numeric_result(value)
            return value
        elif isinstance(val, str) and ("{{" in val or "{%" in val):
            eval_context = {**context_vars, **rendered_inputs, **current_vars}
            template = env.from_string(val)
            rendered = template.render(**eval_context)
            
            # Auto-parse JSON if it looks like a dict/list
            if isinstance(rendered, str) and rendered.strip().startswith(("{", "[")):
                try:
                    # Replace single quotes with double quotes for JSON parsing if needed, 
                    # though Jinja's to_json usually produces valid JSON.
                    parsed = json.loads(rendered.replace("'", '"')) if "'" in rendered and '"' not in rendered else json.loads(rendered)
                    return parsed
                except (ValueError, TypeError):
                    pass
            
            if isinstance(rendered, (dict, list)):
                return rendered
            return parse_numeric_result(rendered)
        else:
            return val

    for var_name, var_val in top_level_vars.items():
        resolved_vars[var_name] = render_val(var_name, var_val, resolved_vars)

    # 2. Evaluate conditions
    conditions_block = blueprint_data.get('conditions', [])
    for cond in conditions_block:
        if isinstance(cond, dict) and cond.get('condition') == 'template':
            template_str = cond.get('value_template', '')
            if template_str:
                eval_context = {**context_vars, **rendered_inputs, **resolved_vars}
                template = env.from_string(template_str)
                if not env_wrapper.filter_bool(template.render(**eval_context)):
                    # If a condition fails, we return the top level variables but mark actions as blocked
                    return {**resolved_vars, "actions_blocked_by_condition": True, "context": json.dumps({"result": {"action_needed": False}})}

    # 3. Resolve action variables if conditions passed
    for action in actions_block:
        if isinstance(action, dict) and 'variables' in action:
            for var_name, var_val in action['variables'].items():
                resolved_vars[var_name] = render_val(var_name, var_val, resolved_vars)

    return resolved_vars


def simulate_modbus_writer_blueprint(blueprint_path, mock_data, max_iterations=25):
    """
    Simulates execution of emhass_modbus_writer.yaml (conditions, if, repeat.while with 1-based repeat.index)
    against mock_data, supporting optional per-iteration state overrides ('iteration_state_changes').
    Returns dict with write_count, final_status, and actions_blocked_by_condition.
    """
    blueprint_data = load_yaml(blueprint_path, SafeLoaderIgnoreUnknown)

    def extract_inputs(input_schema):
        inputs = {}
        for k, v in input_schema.items():
            if isinstance(v, dict):
                if "default" in v:
                    inputs[k] = v["default"]
                elif "input" in v and isinstance(v["input"], dict):
                    inputs.update(extract_inputs(v["input"]))
                elif "selector" in v:
                    inputs[k] = ""
        return inputs

    blueprint_inputs_schema = blueprint_data.get("blueprint", {}).get("input", {})
    input_defaults = extract_inputs(blueprint_inputs_schema)

    sim_data = json.loads(json.dumps(mock_data))
    all_inputs = {**input_defaults, **sim_data.get("inputs", {})}

    def make_env():
        return HomeAssistantMockEnv(sim_data)

    env_wrapper = make_env()
    env = env_wrapper.env

    def resolve_input_or_template(val, eval_ctx, cur_env):
        if isinstance(val, dict) and "!input" in val:
            raw_in = all_inputs.get(val["!input"], "")
            if isinstance(raw_in, str) and ("{{" in raw_in or "{%" in raw_in):
                return cur_env.from_string(raw_in).render(**eval_ctx)
            return raw_in
        if isinstance(val, str) and ("{{" in val or "{%" in val):
            return cur_env.from_string(val).render(**eval_ctx)
        return val

    context_vars = {
        "trigger": sim_data.get("trigger", {}),
        "this": {"entity_id": "automation.test_modbus_writer"}
    }

    resolved_vars = {}
    for var_name, var_val in blueprint_data.get("variables", {}).items():
        resolved_vars[var_name] = resolve_input_or_template(var_val, {**context_vars, **resolved_vars}, env)

    def eval_condition(cond, extra_vars=None):
        cur_wrapper = make_env()
        cur_env = cur_wrapper.env
        eval_ctx = {**context_vars, **resolved_vars, **(extra_vars or {})}
        ctype = cond.get("condition")
        if ctype == "template":
            vt = cond.get("value_template", "")
            rendered = resolve_input_or_template(vt, eval_ctx, cur_env)
            return cur_wrapper.filter_bool(rendered)
        if ctype == "not":
            return not all(eval_condition(c, extra_vars) for c in cond.get("conditions", []))
        if ctype == "or":
            return any(eval_condition(c, extra_vars) for c in cond.get("conditions", []))
        if ctype == "and":
            return all(eval_condition(c, extra_vars) for c in cond.get("conditions", []))
        raise ValueError(f"Unsupported condition type in simulator: {ctype}")

    for cond in blueprint_data.get("conditions", []):
        if not eval_condition(cond):
            status_entity = all_inputs.get("input_status", "")
            final_st = sim_data.get("states", {}).get(status_entity, {}).get("state") if status_entity else None
            return {"write_count": 0, "final_status": final_st, "actions_blocked_by_condition": True}

    write_count = 0
    iteration_changes = sim_data.get("iteration_state_changes", {})

    def set_entity_state(entity_id, option_val):
        if not entity_id:
            return
        sim_data.setdefault("states", {}).setdefault(entity_id, {"attributes": {}})["state"] = str(option_val)

    def run_sequence(seq, extra_vars=None):
        nonlocal write_count
        for step in seq:
            if "if" in step:
                if all(eval_condition(c, extra_vars) for c in step["if"]):
                    run_sequence(step.get("then", []), extra_vars)
                elif "else" in step:
                    run_sequence(step.get("else", []), extra_vars)
            elif "repeat" in step:
                rep = step["repeat"]
                while_conds = rep.get("while", [])
                idx = 1
                while idx <= max_iterations:
                    repeat_ctx = {"repeat": {"index": idx, "first": idx == 1}}
                    if not all(eval_condition(c, repeat_ctx) for c in while_conds):
                        break
                    run_sequence(rep.get("sequence", []), repeat_ctx)
                    # Apply any scripted state changes after iteration `idx` (during delay)
                    changes_after = iteration_changes.get(str(idx), {})
                    for ent_id, new_st in changes_after.items():
                        set_entity_state(ent_id, new_st)
                    idx += 1
            elif step.get("action") == "modbus.write_register":
                write_count += 1
            elif step.get("action") == "input_select.select_option":
                target_ent = step.get("target", {}).get("entity_id")
                if isinstance(target_ent, dict) and "!input" in target_ent:
                    target_ent = all_inputs.get(target_ent["!input"], "")
                opt = step.get("data", {}).get("option", "")
                set_entity_state(target_ent, opt)

    run_sequence(blueprint_data.get("actions", []))
    status_entity = all_inputs.get("input_status", "")
    final_st = sim_data.get("states", {}).get(status_entity, {}).get("state") if status_entity else None
    return {"write_count": write_count, "final_status": final_st, "actions_blocked_by_condition": False}

def load_mock_data(mock_path):
    with open(mock_path, 'r') as f:
        return json.load(f)

def load_scenario(scenario_path):
    """
    Loads a scenario from a JSON file.
    A scenario file should contain:
    - base_mock: path to the base mock file (e.g. 'tests/mocks/emhass_basic_trigger_mock.json')
    - example_inputs: path to example inputs (e.g. 'examples/blueprints/emhass_basic_trigger_dishwasher.yaml')
    - overrides: dictionary of entity state / input overrides
    - trigger: dictionary for the trigger object
    - expected: dictionary of expected results in variables / context
    """
    with open(scenario_path, 'r') as f:
        scenario = json.load(f)
    
    # 1. Load base mock
    mock_data = load_mock_data(scenario.get("base_mock", "tests/mocks/emhass_basic_trigger_mock.json"))
    
    # 2. Apply blueprint example inputs if provided
    if "example_inputs" in scenario:
        example_inputs = load_example_inputs(scenario["example_inputs"])
        mock_data["inputs"].update(example_inputs)
        
    # 3. Apply specific overrides
    if "overrides" in scenario:
        overrides = scenario["overrides"]
        for entity_id, state_val in overrides.items():
            # If the key is already in inputs OR it doesn't look like an entity ID (no dot),
            # treat it as a Blueprint input override.
            if entity_id in mock_data.get("inputs", {}) or "." not in entity_id:
                mock_data["inputs"][entity_id] = state_val
            else:
                if entity_id not in mock_data["states"]:
                    mock_data["states"][entity_id] = {"attributes": {}}
                    
                if isinstance(state_val, dict):
                    if "state" in state_val:
                        mock_data["states"][entity_id]["state"] = state_val["state"]
                    if "attributes" in state_val:
                        mock_data["states"][entity_id]["attributes"].update(state_val["attributes"])
                    if "context" in state_val:
                        mock_data["states"][entity_id]["context"] = state_val["context"]
                    if "last_changed" in state_val:
                        mock_data["states"][entity_id]["last_changed"] = state_val["last_changed"]
                else:
                    mock_data["states"][entity_id]["state"] = str(state_val)

    # 4. Apply trigger
    if "trigger" in scenario:
        mock_data["trigger"] = scenario["trigger"]

    # 5. Apply time override
    if "now" in scenario:
        if isinstance(scenario["now"], int):
            mock_data["now"] = datetime.datetime.fromtimestamp(scenario["now"], tz=datetime.timezone.utc).isoformat()
        else:
            mock_data["now"] = scenario["now"]

    return mock_data, scenario.get("expected", {})

def assert_scenario_result(variables, expected, scenario_name=""):
    """Standardized assertion for scenario results."""
    def to_dict(val):
        if isinstance(val, dict): return val
        if isinstance(val, str):
            try: return json.loads(val.replace("'", '"')) if "'" in val and '"' not in val else json.loads(val)
            except: pass
        return val

    # Check variables directly
    for key, expected_val in expected.get("variables", {}).items():
        actual_val = variables.get(key)
        
        expected_json = to_dict(expected_val)
        actual_json = to_dict(actual_val)

        if isinstance(expected_json, dict) and isinstance(actual_json, dict):
            for k, v in expected_json.items():
                assert actual_json.get(k) == v, f"Variable '{key}'['{k}'] (JSON) mismatch. Expected {v}, got {actual_json.get(k)}\n\nFull Expected Variable:\n{json.dumps(expected_json, indent=2)}\n\nFull Actual Variable:\n{json.dumps(actual_json, indent=2)}"
        else:
            assert actual_val == expected_val, f"Variable '{key}' mismatch.\nExpected: {expected_val}\nActual: {actual_val}"

    # Check result context if present
    if "context" in expected:
        # Resolve 'context' from variables (it might be a JSON string or a dict)
        actual_context_raw = variables.get("context", "{}")
        actual_context = to_dict(actual_context_raw)
        
        # In our blueprints, the actual result is usually under a 'result' key in the context JSON
        actual_result = actual_context.get("result", actual_context) if isinstance(actual_context, dict) else {}
        expected_context = expected["context"]
        
        # Helper for recursive dict comparison
        def assert_dict_match(actual, expected_sub, path=""):
            for k, v in expected_sub.items():
                curr_path = f"{path}.{k}" if path else k
                if isinstance(v, dict):
                    assert_dict_match(actual.get(k, {}), v, curr_path)
                else:
                    if actual.get(k) != v:
                        error_msg = f"Result match failed at {curr_path}. Expected {v}, got {actual.get(k)}\n\nFull Expected Context:\n{json.dumps(expected_context, indent=2)}\n\nFull Actual Context:\n{json.dumps(actual_result, indent=2)}"
                        # Build debug output with all rendered variables
                        debug_sections = [f"--- TEST FAILURE [{scenario_name}] ---\n{error_msg}"]
                        debug_sections.append(f"\nFull Context (all keys):\n{json.dumps(actual_context, indent=2)}")
                        # Include all rendered blueprint variables (snapshot, etc.)
                        vars_dump = {}
                        for var_key, var_val in variables.items():
                            vars_dump[var_key] = to_dict(var_val) if isinstance(var_val, str) else var_val
                        debug_sections.append(f"\nAll Blueprint Variables:\n{json.dumps(vars_dump, indent=2, default=str)}")
                        with open("debug.log", "a") as f:
                            f.write("\n".join(debug_sections) + "\n\n")
                        assert False, f"[{scenario_name}] {curr_path}: expected {v}, got {actual.get(k)} — see debug.log for details"
        
        assert_dict_match(actual_result, expected_context)
