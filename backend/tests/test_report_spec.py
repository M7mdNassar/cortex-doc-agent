import pytest
from pydantic import ValidationError

from src.domain.value_objects.design_spec import DesignSpec, default_spec


def test_default_spec_is_valid():
    for tpl in ("academic", "business", "technical", "executive", "legal"):
        spec = default_spec(tpl)
        assert spec.template == tpl
        assert spec.colors["background"] == "#ffffff"


def test_rejects_unknown_font():
    spec = default_spec("business").model_dump()
    spec["fonts"]["body"]["family"] = "Comic Sans"
    with pytest.raises(ValidationError, match="not available"):
        DesignSpec.model_validate(spec)


def test_rejects_bad_contrast():
    spec = default_spec("business").model_dump()
    spec["colors"]["text"] = "#ffffff"  # white on white
    with pytest.raises(ValidationError, match="contrast"):
        DesignSpec.model_validate(spec)


def test_rejects_invalid_hex():
    spec = default_spec("business").model_dump()
    spec["colors"]["primary"] = "blue"
    with pytest.raises(ValidationError):
        DesignSpec.model_validate(spec)


def test_rejects_giant_font_size():
    spec = default_spec("business").model_dump()
    spec["fonts"]["body"]["size_pt"] = 100
    with pytest.raises(ValidationError):
        DesignSpec.model_validate(spec)
