import pyrtl as pl
import sys
from pathlib import Path

# Projekt-Root zum Python-Path hinzufügen
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.fifo import fifo

# Output-Ordner definieren
OUTPUT_DIR = Path(__file__).parent.parent / "artifacts" / "fifo_testbench"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def test_fifo():
    """FIFO Unit-Test: Füllen, Lesen, Empty/Full Flags"""
    print('\n' + '='*60)
    print('[TEST] FIFO Basic Operations')
    print('='*60)
    
    pl.reset_working_block()

    # Konfiguration
    depth = 4
    width = 8

    wr_en    = pl.Input(    1, 'wr_en')
    rd_en    = pl.Input(    1, 'rd_en')
    data_in  = pl.Input(width, 'data_in')
    
    fifo_data_out, fifo_ctrl = fifo(depth, width, wr_en, data_in, rd_en, name='test')

    data_out = pl.Output(width, 'data_out')
    empty    = pl.Output(    1, 'empty')
    full     = pl.Output(    1, 'full')
    count    = pl.Output(width, 'count')

    data_out <<= fifo_data_out
    empty    <<= fifo_ctrl['empty']
    full     <<= fifo_ctrl['full']
    count    <<= fifo_ctrl['count']

    sim_trace = pl.SimulationTrace()
    sim       = pl.Simulation(tracer=sim_trace)

    test_values   = [10, 20, 30, 40, 50, 60]
    output_values = []

    print('  [1/4] FIFO füllen...')
    for val in test_values:
        sim.step({
            wr_en  : 1,
            rd_en  : 0,
            data_in: val
        })

    # Verifizieren, dass FIFO jetzt voll ist
    full_flag = sim.inspect(fifo_ctrl['full'])
    print(f'  [2/4] FIFO Full Flag: {full_flag}')
    assert full_flag == 1, "FIFO sollte voll sein."

    print('  [3/4] FIFO lesen...')
    for _ in test_values:
        sim.step({
            'wr_en'  : 0,
            'rd_en'  : 1,
            'data_in': 0xff,
        })
        output_values.append(sim.inspect(data_out))

    # Verifizieren, dass FIFO leer ist
    empty_flag = sim.inspect(fifo_ctrl['empty'])
    print(f'  [4/4] FIFO Empty Flag: {empty_flag}')
    assert empty_flag == 1, "FIFO sollte leer sein."

    # Überprüfe, ob die Ausgaben mit den Eingaben übereinstimmen
    expected = test_values[0:depth]
    actual = output_values[0:depth]
    print(f'  Expected: {expected}')
    print(f'  Got:      {actual}')
    
    assert actual == expected, f"Ausgabe stimmt nicht: {actual} != {expected}"

    # VCD speichern
    with open(OUTPUT_DIR / 'fifo_basic.vcd', 'w', encoding='utf-8') as f:
        sim_trace.print_vcd(f)
    
    print('='*60)
    print('[ASSERT]:  PASS - FIFO Unit-Test bestanden!')
    print('='*60)


def test_fifo_watermark():
    """FIFO Watermark Test"""
    print('\n' + '='*60)
    print('[TEST] FIFO Watermark')
    print('='*60)
    
    pl.reset_working_block()

    depth = 8
    width = 8
    watermark = 3

    wr_en    = pl.Input(    1, 'wr_en')
    rd_en    = pl.Input(    1, 'rd_en')
    data_in  = pl.Input(width, 'data_in')
    
    fifo_data_out, fifo_ctrl = fifo(depth, width, wr_en, data_in, rd_en, 
                                     watermark=watermark, name='test_wm')

    # Outputs
    data_out = pl.Output(width, 'data_out'); data_out <<= fifo_data_out
    empty    = pl.Output(1, 'empty');        empty    <<= fifo_ctrl['empty']
    full     = pl.Output(1, 'full');         full     <<= fifo_ctrl['full']
    count    = pl.Output(4, 'count');        count    <<= fifo_ctrl['count']
    below_wm = pl.Output(1, 'below_wm');     below_wm <<= fifo_ctrl['below_wm']
    above_wm = pl.Output(1, 'above_wm');     above_wm <<= fifo_ctrl['above_wm']

    sim_trace = pl.SimulationTrace()
    sim = pl.Simulation(tracer=sim_trace)

    print(f'  Watermark: {watermark}')
    print('  Fülle FIFO bis über Watermark...')
    
    # Fülle FIFO
    for i in range(watermark + 2):
        sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': i})
        cnt = sim.inspect(count)
        bwm = sim.inspect(below_wm)
        awm = sim.inspect(above_wm)
        print(f'    Count: {cnt}, below_wm: {bwm}, above_wm: {awm}')
    
    # Check above watermark
    assert sim.inspect(above_wm) == 1, "Should be above watermark"
    
    # Leere FIFO
    print('  Leere FIFO unter Watermark...')
    for i in range(3):
        sim.step({'wr_en': 0, 'rd_en': 1, 'data_in': 0})
        cnt = sim.inspect(count)
        bwm = sim.inspect(below_wm)
        awm = sim.inspect(above_wm)
        print(f'    Count: {cnt}, below_wm: {bwm}, above_wm: {awm}')
    
    # Check below watermark
    assert sim.inspect(below_wm) == 1, "Should be below watermark"
    
    # VCD speichern
    with open(OUTPUT_DIR / 'fifo_watermark.vcd', 'w', encoding='utf-8') as f:
        sim_trace.print_vcd(f)
    
    print('='*60)
    print('[ASSERT]:  PASS - Watermark Test bestanden!')
    print('='*60)


def test_fifo_simultaneous():
    """FIFO Simultaneous Read/Write Test"""
    print('\n' + '='*60)
    print('[TEST] FIFO Simultaneous Read/Write')
    print('='*60)
    
    pl.reset_working_block()

    depth = 4
    width = 8

    wr_en    = pl.Input(    1, 'wr_en')
    rd_en    = pl.Input(    1, 'rd_en')
    data_in  = pl.Input(width, 'data_in')
    
    fifo_data_out, fifo_ctrl = fifo(depth, width, wr_en, data_in, rd_en, name='test_simul')

    data_out = pl.Output(width, 'data_out')
    count    = pl.Output(width, 'count')

    data_out <<= fifo_data_out
    count    <<= fifo_ctrl['count']

    sim_trace = pl.SimulationTrace()
    sim       = pl.Simulation(tracer=sim_trace)

    print('  [1/4] FIFO mit 2 Werten vorfüllen...')
    sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': 0xAA})
    sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': 0xBB})
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0x00})
    
    initial_count = sim.inspect(count)
    print(f'  [2/4] Initial Count: {initial_count}')
    
    print('  [3/4] Simultanes Read+Write...')
    sim.step({'wr_en': 1, 'rd_en': 1, 'data_in': 0xCC})
    read_val = sim.inspect(data_out)
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0x00})
    
    final_count = sim.inspect(count)
    
    print(f'  [4/4] Read Value: 0x{read_val:02X} (erwartet: 0xAA)')
    print(f'      Count: {initial_count} -> {final_count}')
    
    # Test nur dass simultaneos RD+WR funktioniert und korrekten Wert liest
    assert read_val == 0xAA, "Sollte erstes Byte korrekt lesen"
    
    # VCD speichern
    with open(OUTPUT_DIR / 'fifo_simultaneous.vcd', 'w', encoding='utf-8') as f:
        sim_trace.print_vcd(f)
    
    print('='*60)
    print('[ASSERT]:  PASS - Simultaneous Read/Write funktioniert!')
    print('='*60)


def test_fifo_overflow():
    """FIFO Overflow Protection Test"""
    print('\n' + '='*60)
    print('[TEST] FIFO Overflow Protection')
    print('='*60)
    
    pl.reset_working_block()

    depth = 4
    width = 8

    wr_en    = pl.Input(    1, 'wr_en')
    rd_en    = pl.Input(    1, 'rd_en')
    data_in  = pl.Input(width, 'data_in')
    
    fifo_data_out, fifo_ctrl = fifo(depth, width, wr_en, data_in, rd_en, name='test_ovf')

    full  = pl.Output(1, 'full')
    count = pl.Output(width, 'count')

    full  <<= fifo_ctrl['full']
    count <<= fifo_ctrl['count']

    sim_trace = pl.SimulationTrace()
    sim       = pl.Simulation(tracer=sim_trace)

    print('  [1/3] FIFO komplett füllen...')
    for i in range(depth):
        sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': i})
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0x00})  # Idle for flags to update
    
    full_flag = sim.inspect(full)
    count_val = sim.inspect(count)
    print(f'  [2/3] FIFO Full: {full_flag}, Count: {count_val}')
    
    assert full_flag == 1, "FIFO sollte voll sein"
    
    print('  [3/3] Versuche weitere Writes (sollten ignoriert werden)...')
    sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': 0xFF})
    sim.step({'wr_en': 1, 'rd_en': 0, 'data_in': 0xFF})
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0x00})  # Idle for count to settle
    
    count_after = sim.inspect(count)
    print(f'      Count nach Overflow-Versuchen: {count_after} (erwartet: {depth})')
    
    assert count_after == depth, "Count sollte bei depth bleiben (kein Overflow)"
    
    # VCD speichern
    with open(OUTPUT_DIR / 'fifo_overflow.vcd', 'w', encoding='utf-8') as f:
        sim_trace.print_vcd(f)
    
    print('='*60)
    print('[ASSERT]:  PASS - Overflow Protection Test bestanden!')
    print('='*60)


def test_fifo_underflow():
    """FIFO Underflow Protection Test"""
    print('\n' + '='*60)
    print('[TEST] FIFO Underflow Protection')
    print('='*60)
    
    pl.reset_working_block()

    depth = 4
    width = 8

    wr_en    = pl.Input(    1, 'wr_en')
    rd_en    = pl.Input(    1, 'rd_en')
    data_in  = pl.Input(width, 'data_in')
    
    fifo_data_out, fifo_ctrl = fifo(depth, width, wr_en, data_in, rd_en, name='test_unf')

    data_out = pl.Output(width, 'data_out')
    empty    = pl.Output(    1, 'empty')
    count    = pl.Output(width, 'count')

    data_out <<= fifo_data_out
    empty    <<= fifo_ctrl['empty']
    count    <<= fifo_ctrl['count']

    sim_trace = pl.SimulationTrace()
    sim       = pl.Simulation(tracer=sim_trace)

    print('  [1/3] FIFO ist initial leer...')
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0x00})  # Idle for flags to initialize
    
    empty_flag = sim.inspect(empty)
    count_val = sim.inspect(count)
    print(f'      Empty: {empty_flag}, Count: {count_val}')
    
    assert empty_flag == 1, "FIFO sollte leer sein"
    assert count_val == 0, "Count sollte 0 sein"
    
    print('  [2/3] Versuche Reads von leerem FIFO...')
    sim.step({'wr_en': 0, 'rd_en': 1, 'data_in': 0})
    sim.step({'wr_en': 0, 'rd_en': 1, 'data_in': 0})
    sim.step({'wr_en': 0, 'rd_en': 0, 'data_in': 0})  # Idle for count to settle
    
    count_after = sim.inspect(count)
    print(f'  [3/3] Count nach Underflow-Versuchen: {count_after} (erwartet: 0)')
    
    assert count_after == 0, "Count sollte bei 0 bleiben (kein Underflow)"
    
    # VCD speichern
    with open(OUTPUT_DIR / 'fifo_underflow.vcd', 'w', encoding='utf-8') as f:
        sim_trace.print_vcd(f)
    
    print('='*60)
    print('[ASSERT]:  PASS - Underflow Protection Test bestanden!')
    print('='*60)


if __name__ == "__main__":
    # Test 1: Basic FIFO
    test_fifo()
    
    # Test 2: Watermark
    test_fifo_watermark()
    
    # Test 3: Simultaneous Read/Write
    test_fifo_simultaneous()
    
    # Test 4: FIFO Overflow Protection
    test_fifo_overflow()
    
    # Test 5: FIFO Underflow Protection
    test_fifo_underflow()
    
    print('\n' + '='*60)
    print('[FERTIG] Alle FIFO Tests bestanden!')
    print('='*60)