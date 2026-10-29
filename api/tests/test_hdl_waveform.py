import pytest

from services.hdl_service.apps.errors import InvalidWaveform
from services.hdl_service.apps.waveform import MAX_EMITTED_CHARS, parse_vcd

SAMPLE = """$timescale 1ns $end
$scope module tb $end
$var wire 1 ! clk $end
$var reg 8 # data [7:0] $end
$upscope $end
$enddefinitions $end
#0
0!
b0 #
#5
1!
b1010 #
#10
0!
"""


def test_parses_scalar_and_vector_signals():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=10, max_changes=100)
    assert waveform.timescale == "1ns"
    assert waveform.end_time == 10
    assert waveform.truncated is False
    clk, data = waveform.signals
    assert (clk.name, clk.scope, clk.width) == ("clk", "tb", 1)
    assert clk.changes == [(0, "0"), (5, "1"), (10, "0")]
    assert data.changes == [(0, "00000000"), (5, "00001010")]


def test_change_cap_truncates():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=10, max_changes=3)
    assert waveform.truncated is True
    assert sum(len(signal.changes) for signal in waveform.signals) == 3


def test_signal_cap_truncates():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=1, max_changes=100)
    assert len(waveform.signals) == 1
    assert waveform.truncated is True


def test_malformed_vcd_raises():
    with pytest.raises(InvalidWaveform):
        parse_vcd(b"$scope module tb $end\n0!", max_signals=10, max_changes=100)


def test_missing_enddefinitions_raises():
    vcd = b"$scope module tb $end\n$var wire 1 ! clk $end\n#0\n0!\n"
    with pytest.raises(InvalidWaveform):
        parse_vcd(vcd, max_signals=10, max_changes=100)


def test_undeclared_identifier_raises():
    vcd = b"$scope module tb $end\n$enddefinitions $end\n#0\n0!\n"
    with pytest.raises(InvalidWaveform):
        parse_vcd(vcd, max_signals=10, max_changes=100)


def test_change_before_first_time_raises():
    vcd = b"""$scope module tb $end
$var wire 1 ! clk $end
$enddefinitions $end
0!
"""
    with pytest.raises(InvalidWaveform):
        parse_vcd(vcd, max_signals=10, max_changes=100)


def test_dumpall_before_first_timestamp_uses_time_zero():
    vcd = b"""$timescale 1ps $end
$scope module tb $end
$var wire 1 ! clk $end
$var parameter 32 " WIDTH $end
$upscope $end
$enddefinitions $end
$dumpall
b100 "
1!
$end
#5
0!
"""
    waveform = parse_vcd(vcd, max_signals=10, max_changes=100)
    (clk,) = waveform.signals
    assert clk.changes == [(0, "1"), (5, "0")]


def test_malformed_vector_value_raises():
    vcd = b"""$scope module tb $end
$var reg 4 # data $end
$enddefinitions $end
#0
b10g2 #
"""
    with pytest.raises(InvalidWaveform):
        parse_vcd(vcd, max_signals=10, max_changes=100)


def test_ignores_metadata_and_unsupported_signal_types():
    vcd = b"""$date today $end
$version vcd 1.0 $end
$comment ignored commentary $end
$timescale 1ns $end
$scope module tb $end
$var wire 1 ! clk $end
$var real 1 " temp $end
$var time 64 % stamp $end
$var event 1 & ev $end
$upscope $end
$enddefinitions $end
#0
0!
r1.5 "
b0 %
1&
"""
    waveform = parse_vcd(vcd, max_signals=10, max_changes=100)
    assert waveform.truncated is False
    assert [signal.name for signal in waveform.signals] == ["clk"]


def test_joins_nested_scopes_and_normalizes_vector_values():
    vcd = b"""$timescale 10 ps $end
$scope module top $end
$scope module u0 $end
$var integer 4 # count $end
$upscope $end
$upscope $end
$enddefinitions $end
#2
BXZ1 #
"""
    waveform = parse_vcd(vcd, max_signals=10, max_changes=100)
    (count,) = waveform.signals
    assert (count.name, count.scope, count.width) == ("count", "top.u0", 4)
    assert count.changes == [(2, "0xz1")]
    assert waveform.timescale == "10 ps"


def test_changes_to_declared_signals_beyond_the_cap_are_ignored():
    waveform = parse_vcd(SAMPLE.encode(), max_signals=1, max_changes=100)
    assert waveform.end_time == 10
    assert waveform.signals[0].changes == [(0, "0"), (5, "1"), (10, "0")]


def test_allows_wide_vector_up_to_max_width():
    vcd = b"""$timescale 1ns $end
$scope module tb $end
$var wire 2048 # data $end
$upscope $end
$enddefinitions $end
#0
b1 #
"""
    waveform = parse_vcd(vcd, max_signals=10, max_changes=10)
    (data,) = waveform.signals
    assert data.width == 2048
    assert data.changes == [(0, "0" * 2047 + "1")]
    assert waveform.truncated is False


def test_width_above_max_width_raises():
    wide = b"""$scope module tb $end
$var wire 4097 # data $end
$enddefinitions $end
#0
b1 #
"""
    with pytest.raises(InvalidWaveform):
        parse_vcd(wide, max_signals=10, max_changes=10)

    custom = b"""$scope module tb $end
$var wire 9 # data $end
$enddefinitions $end
#0
b1 #
"""
    with pytest.raises(InvalidWaveform):
        parse_vcd(custom, max_signals=10, max_changes=10, max_width=8)


def test_non_positive_width_raises():
    vcd = b"""$scope module tb $end
$var wire 0 ! clk $end
$enddefinitions $end
#0
0!
"""
    with pytest.raises(InvalidWaveform):
        parse_vcd(vcd, max_signals=10, max_changes=10)


def test_emitted_char_budget_truncates_a_wide_bus():
    width = 4096
    change_count = MAX_EMITTED_CHARS // width + 1000
    changes = "".join(f"#{index}\nb1 #\n" for index in range(change_count))
    vcd = (
        f"$timescale 1ns $end\n$scope module tb $end\n"
        f"$var wire {width} # data $end\n$upscope $end\n"
        f"$enddefinitions $end\n{changes}"
    ).encode()

    waveform = parse_vcd(vcd, max_signals=10, max_changes=1_000_000)

    (data,) = waveform.signals
    emitted = sum(len(value) for _, value in data.changes)
    assert waveform.truncated is True
    assert emitted <= MAX_EMITTED_CHARS
    assert len(data.changes) == MAX_EMITTED_CHARS // width


def test_deep_scope_stack_with_many_ignored_vars_stays_bounded():
    depth = 10_000
    scopes = "".join(f"$scope module s{level} $end\n" for level in range(depth))
    declarations = "".join(
        f"$var wire 1 v{index} sig{index} $end\n" for index in range(500)
    )
    vcd = (
        f"$timescale 1ns $end\n{scopes}{declarations}"
        "$enddefinitions $end\n#0\n0v0\n"
    ).encode()

    waveform = parse_vcd(vcd, max_signals=2, max_changes=10)

    assert [signal.identifier for signal in waveform.signals] == ["v0", "v1"]
    assert waveform.signals[0].scope == ".".join(
        f"s{level}" for level in range(depth)
    )
    assert waveform.signals[0].changes == [(0, "0")]
    assert waveform.truncated is True
