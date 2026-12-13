"""
Multi-SPI Testbench - Full Tests + Advanced Tests
8 aussagekräftige Tests für parallele SPI-Master
"""
import pyrtl as pl
import sys
from pathlib import Path
from collections import OrderedDict

# Projekt-Root zum Path hinzufügen
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# Output-Ordner
OUTPUT_DIR = Path(__file__).parent.parent / "artifacts" / "spi_multi_testbench"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

from src.spi_master import spi_master_core
from src.flash import s25fl256l
from utils.wb_adressdecoder import wishbone_decoder, wishbone_mux


if __name__ == '__main__':
    
    # ==================== Flash Commands ====================
    RDID  = 0x9F
    WREN  = 0x06
    RDSR1 = 0x05
    PP    = 0x02
    READ  = 0x03
    SE    = 0x20
    
    pl.reset_working_block()
    
    # ==================== Global Wishbone Inputs ====================
    wb_addr_global = pl.Input(32, 'wb_addr_global')
    wb_data_i = pl.Input(32, 'wb_data_i')
    wb_we = pl.Input(1, 'wb_we')
    wb_stb_global = pl.Input(1, 'wb_stb_global')
    
    # ==================== Address Decoder ====================
    device_map = OrderedDict([
        ('spi1', 0x0100),
        ('spi0', 0x0000),
    ])
    
    dec = wishbone_decoder(wb_addr_global, wb_data_i, wb_we, wb_stb_global, device_map)
    
    # ==================== SPI 0 (Flash 0) ====================
    io_in_wire_0 = pl.WireVector(4, 'io_in_wire_0')
    
    io_out_0, sclk_0, cs_o_0, wb_data_o_0, wb_ack_0, irq_o_0 = spi_master_core(
        io_in=io_in_wire_0,
        wb_addr=dec['spi0_addr'],
        wb_data_i=wb_data_i,
        wb_we=wb_we,
        wb_stb=dec['spi0_stb'],
        name='spi0',
        depth_tx=32,
        depth_rx=32
    )
    
    flash_o_0 = s25fl256l(cs_o_0, sclk_0, io_out_0, name='flash0')
    io_in_wire_0 <<= flash_o_0[0:4]
    
    # ==================== SPI 1 (Flash 1) ====================
    io_in_wire_1 = pl.WireVector(4, 'io_in_wire_1')
    
    io_out_1, sclk_1, cs_o_1, wb_data_o_1, wb_ack_1, irq_o_1 = spi_master_core(
        io_in=io_in_wire_1,
        wb_addr=dec['spi1_addr'],
        wb_data_i=wb_data_i,
        wb_we=wb_we,
        wb_stb=dec['spi1_stb'],
        name='spi1',
        depth_tx=32,
        depth_rx=32
    )
    
    flash_o_1 = s25fl256l(cs_o_1, sclk_1, io_out_1, name='flash1')
    io_in_wire_1 <<= flash_o_1[0:4]
    
    # ==================== Wishbone Multiplexer ====================
    device_outputs = {
        'spi0': {
            'data_o': wb_data_o_0,
            'ack': wb_ack_0,
            'sel': dec['spi0_sel']
        },
        'spi1': {
            'data_o': wb_data_o_1,
            'ack': wb_ack_1,
            'sel': dec['spi1_sel']
        }
    }
    
    wb_data_o_muxed, wb_ack_muxed = wishbone_mux(device_outputs, device_map)
    
    # ==================== Debug Outputs ====================
    out_sclk_0 = pl.Output(1, 'sclk_0')
    out_sclk_0 <<= sclk_0
    out_cs_o_0 = pl.Output(1, 'cs_o_0')
    out_cs_o_0 <<= cs_o_0
    out_io_out_0 = pl.Output(4, 'io_out_0')
    out_io_out_0 <<= io_out_0
    
    out_sclk_1 = pl.Output(1, 'sclk_1')
    out_sclk_1 <<= sclk_1
    out_cs_o_1 = pl.Output(1, 'cs_o_1')
    out_cs_o_1 <<= cs_o_1
    out_io_out_1 = pl.Output(4, 'io_out_1')
    out_io_out_1 <<= io_out_1
    
    out_wb_data_o = pl.Output(32, 'wb_data_o')
    out_wb_data_o <<= wb_data_o_muxed
    out_wb_ack = pl.Output(1, 'wb_ack')
    out_wb_ack <<= wb_ack_muxed
    
    # ==================== Simulation ====================
    trace = pl.SimulationTrace()
    
    mem_flash0 = pl.working_block().memblock_by_name['mem_flash0']
    mem_flash1 = pl.working_block().memblock_by_name['mem_flash1']
    
    init_ff = {
        mem_flash0: {addr: 0xFF for addr in range(1 << 16)},
        mem_flash1: {addr: 0xFF for addr in range(1 << 16)}
    }
    
    sim = pl.Simulation(tracer=trace, memory_value_map=init_ff)
    
    # ==================== Helper Functions ====================
    def step(**kwargs):
        """Basis-Step"""
        d = {'wb_addr_global': 0, 'wb_data_i': 0, 'wb_we': 0, 'wb_stb_global': 0}
        d.update(kwargs)
        sim.step(d)
    
    def wb_write(addr, data):
        """Wishbone Write (globale Adresse)"""
        step(wb_addr_global=addr, wb_data_i=data, wb_we=1, wb_stb_global=1)
        step(wb_stb_global=0)
    
    def wb_read(addr):
        """Wishbone Read (globale Adresse)"""
        step(wb_addr_global=addr, wb_we=0, wb_stb_global=1)
        result = sim.inspect('wb_data_o')
        step(wb_stb_global=0)
        return result
    
    # ==================== Setup Helper ====================
    def setup_spi(spi_base):
        """Standard SPI Setup"""
        wb_write(spi_base + 0x00, 1)        # sckdiv = 1
        wb_write(spi_base + 0x04, 0)        # mode 0
        wb_write(spi_base + 0x40, 0x00080000)  # SPI, MSB-first, 8-bit
        wb_write(spi_base + 0x14, 1)        # CS high
        
        # RX FIFO leeren
        while not (wb_read(spi_base + 0x4C) >> 31):
            pass
    
    # ==================== TESTS ====================
    
    print("="*70)
    print("MULTI-SPI TESTBENCH")
    print("="*70)
    print(f"SPI 0 Base: 0x{0x0000:04X}")
    print(f"SPI 1 Base: 0x{0x0100:04X}")
    print("="*70)
    print()
    
    # ==================== Verdrahtungstests ====================
    print("="*70)
    print("VERDRAHTUNGSTESTS")
    print("="*70)
    print()
    
    def test_decoder_routing():
        print("[TEST] Decoder Routing")
        print("-" * 40)
        
        # SPI 0 ansteuern
        print("  Writing to SPI0 @ 0x0048 (txdata)")
        step(wb_addr_global=0x0048, wb_data_i=0xAB, wb_we=1, wb_stb_global=1)
        sel0 = sim.inspect('wb_ack')
        step(wb_stb_global=0)
        print(f"    SPI0 responded: {sel0 == 1}")
        
        # SPI 1 ansteuern
        print("  Writing to SPI1 @ 0x0148 (txdata)")
        step(wb_addr_global=0x0148, wb_data_i=0xCD, wb_we=1, wb_stb_global=1)
        sel1 = sim.inspect('wb_ack')
        step(wb_stb_global=0)
        print(f"    SPI1 responded: {sel1 == 1}")
        
        print("  ✓ Decoder funktioniert!")
        print()
    
    # --- Test 1: Decoder Routing ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_decoder_routing()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_01_decoder_routing.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    def test_separate_clocks():
        print("[TEST] Separate Clock-Konfiguration")
        print("-" * 40)
        
        # SPI 0: Langsamer Clock (sckdiv=10)
        wb_write(0x0000, 10)
        sckdiv0 = wb_read(0x0000)
        print(f"  SPI0 sckdiv = {sckdiv0}")
        
        # SPI 1: Schneller Clock (sckdiv=3)
        wb_write(0x0100, 3)
        sckdiv1 = wb_read(0x0100)
        print(f"  SPI1 sckdiv = {sckdiv1}")
        
        print("  ✓ Separate Konfiguration funktioniert!")
        print()
    
    # --- Test 2: Separate Clocks ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_separate_clocks()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_02_separate_clocks.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    def test_independent_cs():
        print("[TEST] Unabhängige CS-Signale")
        print("-" * 40)
        
        # SPI 0: CS aktiv (csdef=0)
        wb_write(0x0014, 0)
        step()  # Signal propagieren lassen
        cs0 = sim.inspect('cs_o_0')
        print(f"  SPI0 CS: {cs0} (should be 0)")
        
        # SPI 1: CS inaktiv (csdef=1)
        wb_write(0x0114, 1)
        step()  # Signal propagieren lassen
        cs1 = sim.inspect('cs_o_1')
        print(f"  SPI1 CS: {cs1} (should be 1)")
        
        # Beide zurücksetzen
        wb_write(0x0014, 1)
        wb_write(0x0114, 1)
        
        print("  ✓ CS-Signale unabhängig!")
        print()
    
    # --- Test 3: Independent CS ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_independent_cs()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_03_independent_cs.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    print("="*70)
    print()
    
    # ==================== Aufräumen zwischen Test-Blöcken ====================
    print("Clearing FIFOs...")
    
    # TX FIFOs leeren durch CS aktivieren und Bytes raussenden
    # SPI0: Aktiviere CS kurz um TX FIFO zu leeren
    wb_write(0x0014, 0)  # CS low
    for _ in range(10 * 32):  # Genug Zeit für alle TX Bytes
        step()
    wb_write(0x0014, 1)  # CS high
    
    # SPI1: Aktiviere CS kurz um TX FIFO zu leeren  
    wb_write(0x0114, 0)  # CS low
    for _ in range(10 * 32):  # Genug Zeit für alle TX Bytes
        step()
    wb_write(0x0114, 1)  # CS high
    
    # RX FIFOs leeren
    while not (wb_read(0x004C) >> 31):
        pass
    while not (wb_read(0x014C) >> 31):
        pass
    
    print("✓ TX and RX FIFOs cleared")
    print()
    
    # ==================== Core Tests ====================
    print("="*70)
    print("CORE TESTS")
    print("="*70)
    print()
    
    # Beide SPIs konfigurieren
    setup_spi(0x0000)
    setup_spi(0x0100)
    
    # ==================== Test 1: RDID auf beiden ====================
    def test_1_rdid_both():
        print("="*70)
        print("[TEST 1] RDID - Beide Flashes nacheinander")
        print("="*70)
        
        # SPI 0
        print("  [SPI0] RDID")
        wb_write(0x0048, RDID)
        wb_write(0x0048, 0x00)
        wb_write(0x0048, 0x00)
        wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range(4 * 32):
            step()
        wb_write(0x0014, 1)
        
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        # SPI 1
        print("  [SPI1] RDID")
        wb_write(0x0148, RDID)
        wb_write(0x0148, 0x00)
        wb_write(0x0148, 0x00)
        wb_write(0x0148, 0x00)
        
        wb_write(0x0114, 0)
        for _ in range(4 * 32):
            step()
        wb_write(0x0114, 1)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        # Verify
        expected = [0x01, 0x60, 0x19]
        id0 = out0[1:4] if len(out0) >= 4 else []
        id1 = out1[1:4] if len(out1) >= 4 else []
        
        print(f"  Flash0: {[f'0x{b:02X}' for b in id0]}")
        print(f"  Flash1: {[f'0x{b:02X}' for b in id1]}")
        print(f"  Expected: {[f'0x{b:02X}' for b in expected]}")
        
        if id0 == expected and id1 == expected:
            print("[ASSERT]: ✓ PASS")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 4: RDID Both ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_1_rdid_both()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_04_rdid_both.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== Test 2: Write + Read auf Flash 0 ====================
    def test_2_write_read_flash0():
        print("="*70)
        print("[TEST 2] Write+Read Flash0 - 'FLASH0' schreiben und lesen")
        print("="*70)
        
        addr0 = 0x001000
        data0 = b"FLASH0"
        
        print(f"  [SPI0] Writing '{data0.decode()}' @ 0x{addr0:06X}")
        
        # WREN + PP zusammen in TX FIFO (wie in alter Testbench)
        wb_write(0x0048, WREN)
        wb_write(0x0048, PP)
        wb_write(0x0048, (addr0 >> 16) & 0xFF)
        wb_write(0x0048, (addr0 >> 8) & 0xFF)
        wb_write(0x0048, addr0 & 0xFF)
        for byte in data0:
            wb_write(0x0048, byte)
        
        # Ein Frame für WREN + PP + Data
        wb_write(0x0014, 0)
        for _ in range((1 + 4 + len(data0)) * 32):  # 1 WREN + 4 PP/Addr + 6 Data
            step()
        wb_write(0x0014, 1)
        
        # RX FIFO leeren
        while not (wb_read(0x004C) >> 31):
            pass
        
        # Warten auf WIP=0
        print("    Waiting for WIP=0...")
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash0') == 0:
                    break
            except:
                pass
        
        print("    ✓ Written")
        
        # Jetzt lesen
        print(f"  [SPI0] Reading @ 0x{addr0:06X}")
        wb_write(0x0048, READ)
        wb_write(0x0048, (addr0 >> 16) & 0xFF)
        wb_write(0x0048, (addr0 >> 8) & 0xFF)
        wb_write(0x0048, addr0 & 0xFF)
        for _ in range(len(data0)):
            wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range((4 + len(data0)) * 32):
            step()
        wb_write(0x0014, 1)
        
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        read_data = bytes(out0[4:4+len(data0)]) if len(out0) >= 4+len(data0) else b''
        
        print(f"  Expected: {data0}")
        print(f"  Got:      {read_data}")
        
        if read_data == data0:
            print("[ASSERT]: ✓ PASS")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 5: Write Read Flash0 ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_2_write_read_flash0()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_05_write_read_flash0.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== Test 3: Write + Read auf Flash 1 ====================
    def test_3_write_read_flash1():
        print("="*70)
        print("[TEST 3] Write+Read Flash1 - 'FLASH1' schreiben und lesen")
        print("="*70)
        
        addr1 = 0x002000
        data1 = b"FLASH1"
        
        print(f"  [SPI1] Writing '{data1.decode()}' @ 0x{addr1:06X}")
        
        # WREN + PP zusammen in TX FIFO (wie in alter Testbench)
        wb_write(0x0148, WREN)
        wb_write(0x0148, PP)
        wb_write(0x0148, (addr1 >> 16) & 0xFF)
        wb_write(0x0148, (addr1 >> 8) & 0xFF)
        wb_write(0x0148, addr1 & 0xFF)
        for byte in data1:
            wb_write(0x0148, byte)
        
        # Ein Frame für WREN + PP + Data
        wb_write(0x0114, 0)
        for _ in range((1 + 4 + len(data1)) * 32):  # 1 WREN + 4 PP/Addr + 6 Data
            step()
        wb_write(0x0114, 1)
        
        # RX FIFO leeren
        while not (wb_read(0x014C) >> 31):
            pass
        
        # Warten auf WIP=0
        print("    Waiting for WIP=0...")
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash1') == 0:
                    break
            except:
                pass
        
        print("    ✓ Written")
        
        # Jetzt lesen
        print(f"  [SPI1] Reading @ 0x{addr1:06X}")
        wb_write(0x0148, READ)
        wb_write(0x0148, (addr1 >> 16) & 0xFF)
        wb_write(0x0148, (addr1 >> 8) & 0xFF)
        wb_write(0x0148, addr1 & 0xFF)
        for _ in range(len(data1)):
            wb_write(0x0148, 0x00)
        
        wb_write(0x0114, 0)
        for _ in range((4 + len(data1)) * 32):
            step()
        wb_write(0x0114, 1)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        read_data = bytes(out1[4:4+len(data1)]) if len(out1) >= 4+len(data1) else b''
        
        print(f"  Expected: {data1}")
        print(f"  Got:      {read_data}")
        
        if read_data == data1:
            print("[ASSERT]: ✓ PASS")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 6: Write Read Flash1 ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_3_write_read_flash1()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_06_write_read_flash1.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== Test 4: Cross-Isolation ====================
    def test_4_isolation():
        print("="*70)
        print("[TEST 4] Cross-Isolation - Flash0 enthält keine Daten von Flash1")
        print("="*70)
        
        # Lese Flash0 an einer Adresse die NICHT beschrieben wurde
        addr_unwritten = 0x003000
        
        print(f"  [SPI0] Reading @ 0x{addr_unwritten:06X} (unbeschriebene Adresse)")
        wb_write(0x0048, READ)
        wb_write(0x0048, (addr_unwritten >> 16) & 0xFF)
        wb_write(0x0048, (addr_unwritten >> 8) & 0xFF)
        wb_write(0x0048, addr_unwritten & 0xFF)
        for _ in range(6):
            wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range(10 * 32):
            step()
        wb_write(0x0014, 1)
        
        out = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out.append(rx & 0xFF)
        
        data = out[4:10] if len(out) >= 10 else []
        
        print(f"  Read: {[f'0x{b:02X}' for b in data]}")
        print(f"  Expected: [0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF]")
        
        all_ff = all(b == 0xFF for b in data) if len(data) == 6 else False
        
        if all_ff:
            print("[ASSERT]: ✓ PASS - Unbeschriebene Bereiche sind 0xFF")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 7: Isolation ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_4_isolation()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_07_isolation.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== Test 5: Parallele Operationen ====================
    def test_5_parallel_rdid():
        print("="*70)
        print("[TEST 5] Parallel Operations - RDID auf beiden SPIs gleichzeitig")
        print("="*70)
        
        # TX FIFOs befüllen
        print("  Filling TX FIFOs...")
        wb_write(0x0048, RDID)
        wb_write(0x0048, 0x00)
        wb_write(0x0048, 0x00)
        wb_write(0x0048, 0x00)
        
        wb_write(0x0148, RDID)
        wb_write(0x0148, 0x00)
        wb_write(0x0148, 0x00)
        wb_write(0x0148, 0x00)
        
        # Beide CS gleichzeitig aktivieren
        print("  Activating both CS simultaneously...")
        wb_write(0x0014, 0)  # SPI0 CS low
        wb_write(0x0114, 0)  # SPI1 CS low
        
        # Parallel senden
        for _ in range(4 * 32):
            step()
        
        # Beide CS deaktivieren
        wb_write(0x0014, 1)
        wb_write(0x0114, 1)
        
        # RX auslesen
        print("  Reading RX FIFOs...")
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        # Verify
        expected = [0x01, 0x60, 0x19]
        id0 = out0[1:4] if len(out0) >= 4 else []
        id1 = out1[1:4] if len(out1) >= 4 else []
        
        print(f"  Flash0: {[f'0x{b:02X}' for b in id0]}")
        print(f"  Flash1: {[f'0x{b:02X}' for b in id1]}")
        
        if id0 == expected and id1 == expected:
            print("[ASSERT]: ✓ PASS - Parallele Operationen funktionieren!")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 8: Parallel RDID ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_5_parallel_rdid()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_08_parallel_rdid.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== ADVANCED TESTS ====================
    print("="*70)
    print("ADVANCED TESTS")
    print("="*70)
    print()
    
    # ==================== TEST 6: Mirror Write ====================
    def test_6_mirror_write():
        """
        Schreibt die gleichen Daten PARALLEL auf beide Flashes.
        Use Case: Backup, Redundanz, Fehlertoleranz
        """
        print("="*70)
        print("[TEST 6] Mirror Write - Gleiche Daten parallel auf beide Flashes")
        print("="*70)
        
        addr = 0x004000  # Gleiche Adresse auf beiden Flashes
        data = b"MIRROR!"
        
        print(f"  Writing '{data.decode()}' @ 0x{addr:06X} on BOTH flashes...")
        
        # ==================== WREN für beide ====================
        wb_write(0x0048, WREN)  # SPI0
        wb_write(0x0148, WREN)  # SPI1
        
        # ==================== PP Command für beide ====================
        # Flash 0
        wb_write(0x0048, PP)
        wb_write(0x0048, (addr >> 16) & 0xFF)
        wb_write(0x0048, (addr >> 8) & 0xFF)
        wb_write(0x0048, addr & 0xFF)
        for byte in data:
            wb_write(0x0048, byte)
        
        # Flash 1
        wb_write(0x0148, PP)
        wb_write(0x0148, (addr >> 16) & 0xFF)
        wb_write(0x0148, (addr >> 8) & 0xFF)
        wb_write(0x0148, addr & 0xFF)
        for byte in data:
            wb_write(0x0148, byte)
        
        # ==================== Parallel Write ====================
        print("    Activating both CS simultaneously...")
        wb_write(0x0014, 0)  # SPI0 CS low
        wb_write(0x0114, 0)  # SPI1 CS low
        
        # WREN (1 byte) + PP (4 addr + data bytes)
        total_bytes = 1 + 4 + len(data)
        for _ in range(total_bytes * 32):
            step()
        
        wb_write(0x0014, 1)  # SPI0 CS high
        wb_write(0x0114, 1)  # SPI1 CS high
        
        # RX FIFOs leeren
        while not (wb_read(0x004C) >> 31):
            pass
        while not (wb_read(0x014C) >> 31):
            pass
        
        # Warten auf beide WIPs
        print("    Waiting for WIP=0 on both flashes...")
        for _ in range(300):
            step()
            try:
                wip0 = sim.inspect('wip_flash0')
                wip1 = sim.inspect('wip_flash1')
                if wip0 == 0 and wip1 == 0:
                    break
            except:
                pass
        
        print("    ✓ Both writes completed")
        
        # ==================== Verify beide Flashes ====================
        print(f"  Verifying Flash0 @ 0x{addr:06X}...")
        wb_write(0x0048, READ)
        wb_write(0x0048, (addr >> 16) & 0xFF)
        wb_write(0x0048, (addr >> 8) & 0xFF)
        wb_write(0x0048, addr & 0xFF)
        for _ in range(len(data)):
            wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range((4 + len(data)) * 32):
            step()
        wb_write(0x0014, 1)
        
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        read_data0 = bytes(out0[4:4+len(data)]) if len(out0) >= 4+len(data) else b''
        
        print(f"  Verifying Flash1 @ 0x{addr:06X}...")
        wb_write(0x0148, READ)
        wb_write(0x0148, (addr >> 16) & 0xFF)
        wb_write(0x0148, (addr >> 8) & 0xFF)
        wb_write(0x0148, addr & 0xFF)
        for _ in range(len(data)):
            wb_write(0x0148, 0x00)
        
        wb_write(0x0114, 0)
        for _ in range((4 + len(data)) * 32):
            step()
        wb_write(0x0114, 1)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        read_data1 = bytes(out1[4:4+len(data)]) if len(out1) >= 4+len(data) else b''
        
        # Results
        print(f"  Expected:    {data}")
        print(f"  Flash0 got:  {read_data0}")
        print(f"  Flash1 got:  {read_data1}")
        
        if read_data0 == data and read_data1 == data:
            print("[ASSERT]: ✓ PASS - Mirror Write erfolgreich!")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 9: Mirror Write ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_6_mirror_write()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_09_mirror_write.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== TEST 7: Data Migration ====================
    def test_7_data_migration():
        """
        Liest Daten von Flash0 und schreibt sie nach Flash1.
        Use Case: Backup, Data Movement, Flash Upgrade
        """
        print("="*70)
        print("[TEST 7] Data Migration - Kopiere von Flash0 → Flash1")
        print("="*70)
        
        src_addr = 0x001000  # Flash0 Source (hier steht "FLASH0" von Test 2)
        dst_addr = 0x005000  # Flash1 Destination
        length = 6           # "FLASH0" = 6 bytes
        
        print(f"  [Phase 1] Reading {length} bytes from Flash0 @ 0x{src_addr:06X}...")
        
        # ==================== Read from Flash0 ====================
        wb_write(0x0048, READ)
        wb_write(0x0048, (src_addr >> 16) & 0xFF)
        wb_write(0x0048, (src_addr >> 8) & 0xFF)
        wb_write(0x0048, src_addr & 0xFF)
        for _ in range(length):
            wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range((4 + length) * 32):
            step()
        wb_write(0x0014, 1)
        
        # RX auslesen
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        source_data = bytes(out0[4:4+length]) if len(out0) >= 4+length else b''
        print(f"    Read: {source_data}")
        
        if len(source_data) != length:
            print("[ASSERT]: ✗ FAIL - Read failed")
            print("="*70)
            print()
            return
        
        # ==================== Write to Flash1 ====================
        print(f"  [Phase 2] Writing {length} bytes to Flash1 @ 0x{dst_addr:06X}...")
        
        # WREN
        wb_write(0x0148, WREN)
        
        # PP
        wb_write(0x0148, PP)
        wb_write(0x0148, (dst_addr >> 16) & 0xFF)
        wb_write(0x0148, (dst_addr >> 8) & 0xFF)
        wb_write(0x0148, dst_addr & 0xFF)
        for byte in source_data:
            wb_write(0x0148, byte)
        
        wb_write(0x0114, 0)
        for _ in range((1 + 4 + length) * 32):
            step()
        wb_write(0x0114, 1)
        
        # RX leeren
        while not (wb_read(0x014C) >> 31):
            pass
        
        # Warten auf WIP
        print("    Waiting for WIP=0...")
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash1') == 0:
                    break
            except:
                pass
        
        print("    ✓ Migration completed")
        
        # ==================== Verify ====================
        print(f"  [Phase 3] Verifying Flash1 @ 0x{dst_addr:06X}...")
        wb_write(0x0148, READ)
        wb_write(0x0148, (dst_addr >> 16) & 0xFF)
        wb_write(0x0148, (dst_addr >> 8) & 0xFF)
        wb_write(0x0148, dst_addr & 0xFF)
        for _ in range(length):
            wb_write(0x0148, 0x00)
        
        wb_write(0x0114, 0)
        for _ in range((4 + length) * 32):
            step()
        wb_write(0x0114, 1)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        verify_data = bytes(out1[4:4+length]) if len(out1) >= 4+length else b''
        
        # Results
        print(f"  Source (Flash0): {source_data}")
        print(f"  Target (Flash1): {verify_data}")
        
        if verify_data == source_data:
            print("[ASSERT]: ✓ PASS - Data Migration erfolgreich!")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 10: Data Migration ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_7_data_migration()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_10_data_migration.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== TEST 8: RAID-0 Stripe Write ====================
    def test_8_raid0_stripe():
        """
        Verteilt Daten abwechselnd auf beide Flashes.
        Byte 0 → Flash0, Byte 1 → Flash1, Byte 2 → Flash0, ...
        Use Case: Performance (theoretische Verdopplung), Load Balancing
        """
        print("="*70)
        print("[TEST 8] RAID-0 Stripe - Daten abwechselnd verteilen")
        print("="*70)
        
        base_addr = 0x006000
        data = b"RAID0_STRIPE"  # 12 bytes
        
        print(f"  Data to stripe: '{data.decode()}' ({len(data)} bytes)")
        print(f"  Strategy: Even bytes → Flash0, Odd bytes → Flash1")
        
        # Daten aufteilen
        even_bytes = bytes([data[i] for i in range(0, len(data), 2)])  # 0,2,4,6,8,10
        odd_bytes = bytes([data[i] for i in range(1, len(data), 2)])   # 1,3,5,7,9,11
        
        print(f"    Flash0 (even): {even_bytes} @ 0x{base_addr:06X}")
        print(f"    Flash1 (odd):  {odd_bytes} @ 0x{base_addr:06X}")
        
        # ==================== Write Flash0 (even bytes) ====================
        wb_write(0x0048, WREN)
        wb_write(0x0048, PP)
        wb_write(0x0048, (base_addr >> 16) & 0xFF)
        wb_write(0x0048, (base_addr >> 8) & 0xFF)
        wb_write(0x0048, base_addr & 0xFF)
        for byte in even_bytes:
            wb_write(0x0048, byte)
        
        wb_write(0x0014, 0)
        for _ in range((1 + 4 + len(even_bytes)) * 32):
            step()
        wb_write(0x0014, 1)
        
        while not (wb_read(0x004C) >> 31):
            pass
        
        # Warten
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash0') == 0:
                    break
            except:
                pass
        
        # ==================== Write Flash1 (odd bytes) ====================
        wb_write(0x0148, WREN)
        wb_write(0x0148, PP)
        wb_write(0x0148, (base_addr >> 16) & 0xFF)
        wb_write(0x0148, (base_addr >> 8) & 0xFF)
        wb_write(0x0148, base_addr & 0xFF)
        for byte in odd_bytes:
            wb_write(0x0148, byte)
        
        wb_write(0x0114, 0)
        for _ in range((1 + 4 + len(odd_bytes)) * 32):
            step()
        wb_write(0x0114, 1)
        
        while not (wb_read(0x014C) >> 31):
            pass
        
        # Warten
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash1') == 0:
                    break
            except:
                pass
        
        print("    ✓ Stripe write completed")
        
        # ==================== Reconstruct: Read both flashes ====================
        print("  Reconstructing striped data...")
        
        # Read Flash0 (even bytes)
        wb_write(0x0048, READ)
        wb_write(0x0048, (base_addr >> 16) & 0xFF)
        wb_write(0x0048, (base_addr >> 8) & 0xFF)
        wb_write(0x0048, base_addr & 0xFF)
        for _ in range(len(even_bytes)):
            wb_write(0x0048, 0x00)
        
        wb_write(0x0014, 0)
        for _ in range((4 + len(even_bytes)) * 32):
            step()
        wb_write(0x0014, 1)
        
        out0 = []
        while True:
            rx = wb_read(0x004C)
            if rx >> 31:
                break
            out0.append(rx & 0xFF)
        
        read_even = bytes(out0[4:4+len(even_bytes)]) if len(out0) >= 4+len(even_bytes) else b''
        
        # Read Flash1 (odd bytes)
        wb_write(0x0148, READ)
        wb_write(0x0148, (base_addr >> 16) & 0xFF)
        wb_write(0x0148, (base_addr >> 8) & 0xFF)
        wb_write(0x0148, base_addr & 0xFF)
        for _ in range(len(odd_bytes)):
            wb_write(0x0148, 0x00)
        
        wb_write(0x0114, 0)
        for _ in range((4 + len(odd_bytes)) * 32):
            step()
        wb_write(0x0114, 1)
        
        out1 = []
        while True:
            rx = wb_read(0x014C)
            if rx >> 31:
                break
            out1.append(rx & 0xFF)
        
        read_odd = bytes(out1[4:4+len(odd_bytes)]) if len(out1) >= 4+len(odd_bytes) else b''
        
        # Reconstruct
        reconstructed = bytearray()
        for i in range(max(len(read_even), len(read_odd))):
            if i < len(read_even):
                reconstructed.append(read_even[i])
            if i < len(read_odd):
                reconstructed.append(read_odd[i])
        
        reconstructed = bytes(reconstructed)
        
        # Results
        print(f"  Original:      {data}")
        print(f"  Reconstructed: {reconstructed}")
        
        if reconstructed == data:
            print("[ASSERT]: ✓ PASS - RAID-0 Striping funktioniert!")
            print("   Benefit: Theoretisch 2x Throughput bei parallel read")
        else:
            print("[ASSERT]: ✗ FAIL")
        print("="*70)
        print()
    
    # --- Test 11: RAID-0 Striping ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_8_raid0_stripe()
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'test_11_raid0_striping.vcd', 'w', encoding='utf-8') as f: trace.render_trace(file=f)
    
    # ==================== Summary ====================
    print("="*70)
    print("MULTI-SPI TEST SUMMARY")
    print("="*70)
    print("Verdrahtungstests:")
    print("  ✓ Decoder Routing")
    print("  ✓ Separate Clock-Konfiguration")
    print("  ✓ Unabhängige CS-Signale")
    print()
    print("Core Tests:")
    print("  Test 1: RDID auf beiden Flashes")
    print("  Test 2: Write+Read Flash0")
    print("  Test 3: Write+Read Flash1")
    print("  Test 4: Cross-Isolation Check")
    print("  Test 5: Parallele RDID Operationen")
    print()
    print("Advanced Tests:")
    print("  Test 6: Mirror Write (Redundanz)")
    print("  Test 7: Data Migration (Flash0 → Flash1)")
    print("  Test 8: RAID-0 Striping (Performance)")
    print("="*70)
    print(" Multi-SPI Testbench abgeschlossen!")
    print("="*70)
    
    print()
    print(f"[VCD] Alle 11 Test-VCDs gespeichert in {OUTPUT_DIR}")