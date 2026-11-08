from services.synthesis_service.apps.bundle import discover_rtl_sources


def test_discover_rtl_sources_returns_bundle_relative_paths() -> None:
    paths = [
        "project.yaml",
        "src/rtl/counter.v",
        "src/rtl/alu.v",
        "src/tb/counter_tb.sv",
        "src/dv/results.json",
    ]

    assert discover_rtl_sources(paths) == ["src/rtl/alu.v", "src/rtl/counter.v"]


def test_discover_rtl_sources_supports_flat_bundles() -> None:
    paths = ["rtl/counter.v", "tb/counter_tb.sv"]

    assert discover_rtl_sources(paths) == ["rtl/counter.v"]
