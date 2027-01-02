"""Tests for the YAML and Jinja template caches of the test helper."""
import jinja2
import pytest
import yaml

import ha_mock


class _DictInputLoader(yaml.SafeLoader):
    pass


_DictInputLoader.add_constructor('!input', lambda loader, node: {"!input": loader.construct_scalar(node)})


class _StringInputLoader(yaml.SafeLoader):
    pass


_StringInputLoader.add_constructor('!input', lambda loader, node: loader.construct_scalar(node))


def _write_yaml(tmp_path, content):
    path = tmp_path / "file.yaml"
    path.write_text(content, encoding="utf-8")
    return str(path)


def _env(state):
    return ha_mock.HomeAssistantMockEnv({"states": {"sensor.x": state}})


def test_load_yaml_returns_independent_copies(tmp_path):
    path = _write_yaml(tmp_path, "outer:\n  items: [1, 2]\n")

    first = ha_mock.load_yaml(path)
    first["outer"]["items"].append(3)
    first["added"] = True

    assert ha_mock.load_yaml(path) == {"outer": {"items": [1, 2]}}


def test_load_yaml_keeps_the_input_convention_of_each_loader(tmp_path):
    path = _write_yaml(tmp_path, "value: !input my_input\n")

    assert ha_mock.load_yaml(path, _DictInputLoader) == {"value": {"!input": "my_input"}}
    assert ha_mock.load_yaml(path, _StringInputLoader) == {"value": "my_input"}
    assert ha_mock.load_yaml(path, _DictInputLoader) == {"value": {"!input": "my_input"}}


def test_load_yaml_parses_a_file_once(tmp_path, monkeypatch):
    path = _write_yaml(tmp_path, "value: 1\n")
    calls = []
    original_load = yaml.load

    def counting_load(stream, Loader):
        calls.append(Loader)
        return original_load(stream, Loader=Loader)

    # yaml.safe_load uses yaml.load as well, so this counts every parse
    monkeypatch.setattr(yaml, "load", counting_load)

    ha_mock.load_yaml(path)
    ha_mock.load_yaml(path)

    assert len(calls) == 1


@pytest.mark.parametrize("template", [
    "{{ states('sensor.x') }}",
    # Constant expression, Jinja must not evaluate it at compile time
    "{{ 'sensor.x' | states }}",
], ids=["global_function", "constant_filter"])
def test_shared_template_source_uses_the_states_of_each_environment(template):
    assert _env("first").env.from_string(template).render() == "first"
    assert _env("second").env.from_string(template).render() == "second"


def test_same_template_source_is_compiled_once(monkeypatch):
    calls = []
    original_compile = jinja2.Environment._compile

    def counting_compile(self, source, filename):
        calls.append(filename)
        return original_compile(self, source, filename)

    # _compile turns the generated Python source into a code object, the expensive step
    monkeypatch.setattr(jinja2.Environment, "_compile", counting_compile)
    # Used by this test only, so no earlier test can have compiled it
    template = "{{ states('sensor.x') }} compile count"

    assert _env("first").env.from_string(template).render() == "first compile count"
    assert _env("second").env.from_string(template).render() == "second compile count"
    assert len(calls) == 1
