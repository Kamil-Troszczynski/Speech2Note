"""Configuration validation (config.py)."""
from __future__ import annotations

import pytest

from speech2note.config import (
    BatchConfig, EngineConfig, LiveConfig, parse_language_list, validate_language, validate_model,
)
from speech2note.exceptions import ConfigError


@pytest.mark.parametrize(
    "name",
    ["tiny", "base", "small", "medium", "large-v3", "large-v2", "large", "turbo",
     "small.en", "tiny.en", "large-v3-turbo", "distil-large-v3"],
)
def test_known_model_names_are_accepted(name):
    assert validate_model(name) == name


@pytest.mark.parametrize("name", ["huge", "tiny.de", "small.EN", "large-v9", "gpt-4"])
def test_unknown_model_name_raises_config_error(name):
    with pytest.raises(ConfigError, match="Unknown model"):
        validate_model(name)


def test_existing_local_directory_is_accepted_as_model(tmp_path):
    model_dir = tmp_path / "my-ct2-model"
    model_dir.mkdir()

    assert validate_model(str(model_dir)) == str(model_dir)
    assert EngineConfig(model_size=str(model_dir)).model_size == str(model_dir)


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_model_name_is_rejected(name):
    # Path("").is_dir() is True (it means the current directory), so a blank name slips through.
    with pytest.raises(ConfigError):
        validate_model(name)


def test_nonexistent_path_is_not_accepted_as_model(tmp_path):
    with pytest.raises(ConfigError):
        validate_model(str(tmp_path / "missing-model"))


@pytest.mark.parametrize("code", ["pl", "en", None])
def test_valid_language_codes_are_accepted(code):
    assert validate_language(code) == code


@pytest.mark.parametrize("code", ["xx", "klingon", "pl-PL"])
def test_invalid_language_codes_raise_config_error(code):
    with pytest.raises(ConfigError):
        validate_language(code)


@pytest.mark.parametrize("workers", [0, -1])
def test_non_positive_workers_rejected(workers):
    with pytest.raises(ConfigError):
        BatchConfig(workers=workers)


@pytest.mark.parametrize("workers", [None, 1, 8])
def test_valid_workers_accepted(workers):
    assert BatchConfig(workers=workers).workers == workers


@pytest.mark.parametrize(
    "kwargs",
    [
        {"device": "tpu"},
        {"cpu_threads": -1},
        {"beam_size": 0},
        {"language": "klingon"},
    ],
)
def test_invalid_engine_config_rejected(kwargs):
    with pytest.raises(ConfigError):
        EngineConfig(**kwargs)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"max_chunk_seconds": 0},
        {"max_chunk_seconds": -5},
        {"silence_ms": 0},
        {"min_speech_ms": -1},
        {"sample_rate": 0},
        {"queue_maxsize": 0},
    ],
)
def test_invalid_live_config_rejected(kwargs):
    with pytest.raises(ConfigError):
        LiveConfig(**kwargs)


def test_defaults_are_valid():
    EngineConfig()
    BatchConfig()
    LiveConfig()


@pytest.mark.parametrize("text, code", [("Polish", "pl"), ("english", "en"), (" Haitian Creole ", "ht"), ("PL", "pl")])
def test_full_language_names_are_accepted(text, code):
    assert validate_language(text) == code


def test_parse_language_list_accepts_names_and_codes_together():
    assert parse_language_list("English, pl, polish") == ("en", "pl")


def test_every_whisper_language_has_a_unique_name():
    from speech2note.config import LANGUAGE_NAMES, language_name

    assert len(set(LANGUAGE_NAMES.values())) == len(LANGUAGE_NAMES)
    assert language_name("pl") == "Polish" and language_name("zz") == "zz"
