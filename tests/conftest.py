import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def cfg():
    return yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def profile():
    return yaml.safe_load((ROOT / "profile.yaml").read_text(encoding="utf-8"))


def load_fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def make():
    """Fábrica de vaga normalizada mínima para testes de filtro/score."""
    from vagas.normalize import make_job

    def _m(**kw):
        base = dict(source="lever", title="Senior Analytics Engineer", company="ACME", location="Remote - Brazil",
                    is_remote=True, modalidade="remoto", regioes_aceitas=["Brazil"], seniority_inferida="senior",
                    url="https://jobs.example.com/1", description="Requirements:\n- SQL\n- Python\n- Databricks",
                    stack_tags=["databricks", "python", "sql"])
        base.update(kw)
        return make_job(**base)
    return _m
