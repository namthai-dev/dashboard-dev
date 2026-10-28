from services.hdl_service.apps.ports import Toolchain
from services.hdl_service.infras.eda.icarus import IcarusCompiler, IcarusSimulator
from services.hdl_service.infras.eda.netlistsvg import NetlistsvgRenderer
from services.hdl_service.infras.eda.yosys import YosysSynthesizer


def build_toolchain() -> Toolchain:
    """Build the four EDA adapters the worker's job function uses."""
    return Toolchain(
        compiler=IcarusCompiler(),
        simulator=IcarusSimulator(),
        synthesizer=YosysSynthesizer(),
        schematic_renderer=NetlistsvgRenderer(),
    )
