"""#2299 option A: CJ_MODEL_PROVIDER=deepseek adds a DeepSeek STREAM@2 answer provider; absent stays DashScope."""
import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from cj_agent.provider import (DEEPSEEK_BASE, DEEPSEEK_MODEL, M4_BASE, M4_MODEL, M4_NATIVE_TURN_BUFFERED,
                               M4_NATIVE_TURN_PROFILE_V2)
from cj_api.real_services import RealServices


def build(tmp_path, **extra):
    (tmp_path / 'auth').mkdir(exist_ok=True)
    (tmp_path / 'auth/invited.json').write_text(json.dumps(['m4-synthetic-fixture']))
    env = dict(HOME=str(tmp_path / 'home'), CJ_M4_SYNTHETIC_ONLY='1', CJ_MODEL_API_KEY='fixture-dashscope',
               CJ_AMAP_WEB_KEY='fixture-amap-web-key-0001', **extra)
    with patch.dict(os.environ, env, clear=True), patch.object(Path, 'home', return_value=tmp_path / 'home'):
        return RealServices.from_environment(tmp_path / 'auth')


@pytest.mark.parametrize('extra', [{}, dict(CJ_MODEL_PROVIDER='dashscope')])
def test_absent_or_dashscope_keeps_the_original_provider(tmp_path, extra):
    model = build(tmp_path, **extra).model
    assert (model.config.base_url, model.config.model_id) == (M4_BASE, M4_MODEL)
    assert model.supplier.strict_schema and model.answer is None
    assert model.supplier_for(M4_NATIVE_TURN_BUFFERED) is model.supplier


def test_deepseek_answers_only_stream2_with_its_own_key_on_the_same_journal(tmp_path):
    model = build(tmp_path, CJ_MODEL_PROVIDER='deepseek', CJ_DEEPSEEK_API_KEY='fixture-deepseek').model
    # The registered model stays DashScope: runtime pins, c0 and structured calls are unchanged.
    assert (model.config.base_url, model.config.model_id) == (M4_BASE, M4_MODEL)
    assert model.config.api_key == 'fixture-dashscope'
    assert (model.answer.config.base_url, model.answer.config.model_id) == (DEEPSEEK_BASE, DEEPSEEK_MODEL)
    assert model.answer.config.api_key == 'fixture-deepseek' and not model.answer.supplier.strict_schema
    assert model.answer.authorization is model.authorization
    assert model.supplier_for(M4_NATIVE_TURN_BUFFERED).model_id == DEEPSEEK_MODEL
    assert model.supplier_for(M4_NATIVE_TURN_PROFILE_V2).model_id == M4_MODEL


@pytest.mark.parametrize('extra,reason', [(dict(CJ_MODEL_PROVIDER='deepseek'), 'one explicit secret source'),
                                          (dict(CJ_MODEL_PROVIDER='DeepSeek'), 'explicit CJ_MODEL_PROVIDER'),
                                          (dict(CJ_MODEL_PROVIDER=''), 'explicit CJ_MODEL_PROVIDER')])
def test_missing_key_or_unknown_supplier_refuses_to_start(tmp_path, extra, reason):
    with pytest.raises(ValueError, match=reason):
        build(tmp_path, **extra)
