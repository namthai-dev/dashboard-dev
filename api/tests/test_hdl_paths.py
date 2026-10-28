import pytest

from services.hdl_service.domains.entities import FileLanguage
from services.hdl_service.domains.paths import (
    InvalidIdentifier,
    InvalidPath,
    UnsupportedExtension,
    language_for_path,
    validate_identifier,
    validate_path,
)


@pytest.mark.parametrize(
    "path",
    ["rtl/top.sv", "tb/alu_tb.sv", "a.b/c-d_e/f", "rtl"],
)
def test_accepts_canonical_paths(path):
    assert validate_path(path) == path


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/etc/passwd",
        "../x.sv",
        "rtl/../tb/x.sv",
        "rtl//x.sv",
        "rtl/",
        "rtl\\x.sv",
        "rtl/x\x00.sv",
        "project.yaml",
        "project.yaml/rtl.sv",
        "project.yaml/nested/top.v",
    ],
)
def test_rejects_unsafe_paths(path):
    with pytest.raises(InvalidPath):
        validate_path(path)


def test_rejects_too_many_segments():
    with pytest.raises(InvalidPath):
        validate_path("/".join(["a"] * 11))


def test_maps_extensions_case_insensitively():
    assert language_for_path("rtl/top.SV") is FileLanguage.SYSTEMVERILOG
    assert language_for_path("rtl/top.vh") is FileLanguage.VERILOG
    assert language_for_path("constraints/design.sdc") is FileLanguage.SDC


def test_rejects_unknown_extension():
    with pytest.raises(UnsupportedExtension):
        language_for_path("rtl/top.vhd")


@pytest.mark.parametrize("name", ["top", "_alu", "a$b9"])
def test_accepts_identifiers(name):
    assert validate_identifier(name) == name


@pytest.mark.parametrize("name", ["", "9top", "a-b", "a b", "a/b"])
def test_rejects_identifiers(name):
    with pytest.raises(InvalidIdentifier):
        validate_identifier(name)
