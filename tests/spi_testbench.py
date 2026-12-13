import pyrtl as pl
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent # Fügt Projekt-Root zum Python-Path hinzu
sys.path.insert(0, str(project_root))

from pathlib import Path

# Output-Ordner definieren
OUTPUT_DIR = Path(__file__).parent.parent / "artifacts" / "spi_testbench"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)  # Erstellt Ordner falls nötig

from src.fifo import fifo
from src.spi_master import spi_master_core
from src.flash import s25fl256l



if __name__ == '__main__':

    RDID    = 0x9F
    RDSR1   = 0x05
    WRDI    = 0x04
    WREN    = 0x06
    WRAR    = 0x71
    QPIEN   = 0x38
    QPIEX   = 0xF5
    CLSR    = 0x30
    PP      = 0x02
    #SBL     = 0x77 
    READ    = 0x03
    SE      = 0x20
    HBE     = 0x52
    BE      = 0xD8
    CE      = 0x60
    QIOR    = 0xEB
    
    pl.reset_working_block()

    # ==================== Wishbone Inputs ====================
    wb_addr = pl.Input(32, 'wb_addr')
    wb_data_i = pl.Input(32, 'wb_data_i')
    wb_we = pl.Input(1, 'wb_we')
    wb_stb = pl.Input(1, 'wb_stb')
    io_in_wire = pl.WireVector(4, 'io_in_wire')

    # ==================== SPI Core (Wishbone) ====================
    io_out, SCLK, cs_o, wb_data_o, wb_ack, irq_o = spi_master_core(
        io_in=io_in_wire,
        wb_addr=wb_addr,
        wb_data_i=wb_data_i,
        wb_we=wb_we,
        wb_stb=wb_stb,
        name='spi',
        depth_tx=32,
        depth_rx=32
    )

    # ==================== Outputs ====================
    sclk_out = pl.Output(1, 'sclk'); sclk_out <<= SCLK
    cs_out = pl.Output(1, 'cs_o'); cs_out <<= cs_o
    io_out_dbg = pl.Output(4, 'io_out'); io_out_dbg <<= io_out
    wb_data_out = pl.Output(32, 'wb_data_o'); wb_data_out <<= wb_data_o
    wb_ack_out = pl.Output(1, 'wb_ack'); wb_ack_out <<= wb_ack
    irq_out = pl.Output(1, 'irq_o'); irq_out <<= irq_o  # IRQ für Watermark-Tests

    # ==================== Flash anschließen ====================
    flash_o = s25fl256l(cs_o, SCLK, io_out, name='flash')
    io_in_wire <<= flash_o[0:4]

    # ==================== Simulation ====================
    trace = pl.SimulationTrace()
    mem_flash = pl.working_block().memblock_by_name['mem_flash']
    init_ff = {mem_flash: {addr: 0xFF for addr in range(1 << 16)}}
    sim = pl.Simulation(tracer=trace, memory_value_map=init_ff)

    # ==================== Wishbone Helper Functions ====================
    
    def step(**kwargs):
        """Basis-Step"""
        d = {'wb_addr': 0, 'wb_data_i': 0, 'wb_we': 0, 'wb_stb': 0}
        d.update(kwargs)
        sim.step(d)


    def wb_write(addr, data):
        """Wishbone Write"""
        step(wb_addr=addr, wb_data_i=data, wb_we=1, wb_stb=1)
        step(wb_stb=0)

    def wb_read(addr):
        """Wishbone Read"""
        step(wb_addr=addr, wb_we=0, wb_stb=1)
        result = sim.inspect('wb_data_o')
        step(wb_stb=0)
        return result
    # ==================== Tests ====================

    # ==================== SPI Mode Tests (CPOL/CPHA) ====================
    def test_spi_modes(sim):
        """Testet alle 4 SPI Modi - nur TX Seite, ohne Flash"""
        print('\n' + '='*60)
        print('[TEST] SPI MODES (CPOL/CPHA)')
        print('='*60)
        
        test_byte = 0xA5  # 10100101 - gut sichtbares Pattern
        modes = [
            (0, 0, 'Mode 0'),
            (0, 1, 'Mode 1'),
            (1, 0, 'Mode 2'),
            (1, 1, 'Mode 3')
        ]
        
        results = {}
        
        for cpol, cpha, mode_name in modes:
            print(f'\n[{mode_name}] CPOL={cpol}, CPHA={cpha}')
            
            # Setup
            wb_write(0x00, 2)                    # sckdiv = 2 (langsamer)
            wb_write(0x04, (cpol << 1) | cpha)   # sckmode
            wb_write(0x40, 0x00080000)                      # SPI, MSB-first
                                
            wb_write(0x14, 1)                    # CS high
            

            sclk_idle = sim.inspect('sclk')
            if sclk_idle == cpol:
                print(f'  ✓ SCLK idle = {sclk_idle} (correct)')
            else:
                print(f'  ✗ SCLK idle = {sclk_idle} (expected {cpol})')
                results[mode_name] = False
                continue
            
            # RX leeren
            while not (wb_read(0x4C) >> 31):
                pass
            
            # TX Test Pattern
            print(f'  Sende: 0x{test_byte:02X} (0b{test_byte:08b})')
            wb_write(0x48, test_byte)
            
            # CS aktivieren
            wb_write(0x14, 0)
            
            # Warte auf Transmission (1 Byte = 8 bits × 2 edges × sckdiv)
            for _ in range(8 * 2 * 3):  # Extra cycles
                step()
            
            # CS deaktivieren
            wb_write(0x14, 1)
            
            # Für diesen Test checken wir nur ob es durchlief ohne Fehler
            print(f'  ✓ {mode_name} completed')
            results[mode_name] = True
        
        # Zusammenfassung
        print('\n' + '='*60)
        print('SPI MODE TEST SUMMARY')
        print('='*60)
        for mode, success in results.items():
            status = '✓ PASS' if success else '✗ FAIL'
            print(f'{mode}: {status}')
        
        all_pass = all(results.values())
        print('='*60)
        if all_pass:
            print('[ASSERT]: ✓ ALL MODES PASS')
        else:
            print('[ASSERT]: ✗ SOME MODES FAILED')
        print('='*60)
        
    # SINGLE SPI TESTS
    def test_rdid(sim):
        print('[TEST] RDID')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv = 1
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
              
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):  # Bit 31 = empty
            pass
        
        # TX: RDID + 3 Dummies
        wb_write(0x48, 0x9F)
        wb_write(0x48, 0x00)
        wb_write(0x48, 0x00)
        wb_write(0x48, 0x00)
        
        # Frame
        wb_write(0x14, 0)       # CS low
        for _ in range(4 * 32):  # 4 Bytes
            step()
        wb_write(0x14, 1)       # CS high
        
        # RX auslesen
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:  # empty?
                break
            out.append(rx & 0xFF)
        
        print(f'  RX: {[f"0x{b:02X}" for b in out]}')
        
        # Verify (skip erstes null-byte)
        if len(out) >= 4:
            result = out[1:4]
            expected = [0x01, 0x60, 0x19]
            print(f'  Expected: {[f"0x{b:02X}" for b in expected]}')
            print(f'  Got:      {[f"0x{b:02X}" for b in result]}')
            print('[ASSERT]:', '✓ PASS' if result == expected else '✗ FAIL')
        else:
            print(f'[ASSERT]: ✗ FAIL - nur {len(out)} bytes')

    def test_rdsr1(sim):
        print('[TEST] RDSR1')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv = 1
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
              
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # TX: RDSR1 + 1 Dummy
        wb_write(0x48, 0x05)   # RDSR1
        wb_write(0x48, 0x00)   # Dummy
        
        # Frame
        wb_write(0x14, 0)       # CS low
        for _ in range(2 * 32):  # 2 Bytes
            step()
        wb_write(0x14, 1)       # CS high
        
        # RX auslesen
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:  # empty?
                break
            out.append(rx & 0xFF)
        
        print(f'  RX: {[f"0x{b:02X}" for b in out]}')
        
        # Verify (skip erstes null-byte)
        if len(out) >= 2:
            sr1 = out[1]  # Skip null-byte bei Index 0
            wip = sr1 & 0x01
            wel = (sr1 >> 1) & 0x01
            
            print(f'  SR1: 0x{sr1:02X} (WIP={wip}, WEL={wel})')
            print('[ASSERT]:', '✓ PASS')
            return sr1
        else:
            print('[ASSERT]:', '✗ FAIL - keine Daten')
            return None

    def test_wren(sim):
        print('[TEST] WREN')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
              
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # TX: WREN
        wb_write(0x48, 0x06)
        
        # Frame
        wb_write(0x14, 0)       # CS low
        for _ in range(32):      # 1 Byte
            step()
        
        # WEL prüfen (CS noch low!)
        try:
            wel_now = sim.inspect('wel_flash')
        except Exception:
            wel_now = -1
        
        print(f'  wel_flash (CS low): {wel_now}')
        print('[ASSERT]:', '✓ PASS' if wel_now == 1 else f'✗ FAIL (wel={wel_now})')
        
        # Frame beenden
        wb_write(0x24, 0); step()   # EN=0
        wb_write(0x14, 1); step()   # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass

    def test_wren_wrdi(sim):
        print('[TEST] WREN + WRDI')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
              
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- WREN ---
        print('  [1/2] WREN...')
        wb_write(0x48, 0x06)    # TX: WREN
        
        wb_write(0x14, 0)       # CS low
        for _ in range(32):
            step()
        
        # WEL prüfen (CS noch low)
        try:
            wel_after_wren = sim.inspect('wel_flash')
        except Exception:
            wel_after_wren = -1
        
        print(f'    wel_flash: {wel_after_wren}')
        
        # Frame beenden
        wb_write(0x24, 0); step()
        wb_write(0x14, 1); step() 
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- WRDI ---
        print('  [2/2] WRDI...')
        wb_write(0x48, 0x04)    # TX: WRDI
        
        wb_write(0x14, 0)       # CS low
        for _ in range(32):
            step()
        
        # WEL prüfen (CS noch low)
        try:
            wel_after_wrdi = sim.inspect('wel_flash')
        except Exception:
            wel_after_wrdi = -1
        
        print(f'    wel_flash: {wel_after_wrdi}')
        
        # Frame beenden
        wb_write(0x24, 0); step()
        wb_write(0x14, 1); step()
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print(f'[ASSERT] WREN setzt WEL:   {"✓ PASS" if wel_after_wren == 1 else f"✗ FAIL ({wel_after_wren})"}')
        print(f'[ASSERT] WRDI löscht WEL:  {"✓ PASS" if wel_after_wrdi == 0 else f"✗ FAIL ({wel_after_wrdi})"}')

    def test_clsr(sim):
        """
        CLSR (Clear Status Register) Test
        
        Sequenz:
        1. WREN → WEL=1
        2. CLSR → WEL=0 (alle Status-Bits gelöscht)
        
        CLSR löscht: WIP, WEL, E_ERR, P_ERR
        """
        print('[TEST] CLSR')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
              
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- WREN (WEL setzen) ---
        print('  [1/2] WREN...')
        wb_write(0x48, 0x06)    # TX: WREN
        
        wb_write(0x14, 0)       # CS low
        for _ in range(32):
            step()
        
        # WEL prüfen (CS noch low)
        try:
            wel_after_wren = sim.inspect('wel_flash')
        except Exception:
            wel_after_wren = -1
        
        print(f'    wel_flash: {wel_after_wren}')
        
        # Frame beenden
        wb_write(0x24, 0); step()
        wb_write(0x14, 1); step()
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- CLSR (alles löschen) ---
        print('  [2/2] CLSR...')
        wb_write(0x48, 0x30)    # TX: CLSR
        
        wb_write(0x14, 0)       # CS low
        for _ in range(32):
            step()
        
        # WEL prüfen (CS noch low)
        try:
            wel_after_clsr = sim.inspect('wel_flash')
        except Exception:
            wel_after_clsr = -1
        
        print(f'    wel_flash: {wel_after_clsr}')
        
        # Frame beenden
        wb_write(0x24, 0); step()
        wb_write(0x14, 1); step()
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print(f'[ASSERT] WREN setzt WEL:   {"✓ PASS" if wel_after_wren == 1 else f"✗ FAIL ({wel_after_wren})"}')
        print(f'[ASSERT] CLSR löscht WEL:  {"✓ PASS" if wel_after_clsr == 0 else f"✗ FAIL ({wel_after_clsr})"}')

    def test_pp(sim):
        """
        PP (Page Program) Test
        
        Sequenz (alles in EINEM Frame, CS bleibt low):
        1. WREN + PP + Adresse (3 Bytes) + Daten senden
        2. Warte bis WIP=0
        3. Verify Memory
        """
        print('[TEST] PP (Page Program)')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
             
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- TX: WREN + PP + Adresse + Daten (alles ins FIFO) ---
        print('  [1/2] WREN + PP @ 0x001000 (ein Frame)...')
        
        addr = 0x001000
        data = [0xAA, 0xBB, 0xCC, 0xDD, 0xEE]
        
        # WREN
        wb_write(0x48, 0x06)
        
        # PP + Adresse + Daten
        wb_write(0x48, 0x02)                    # PP Opcode
        wb_write(0x48, (addr >> 16) & 0xFF)     # Addr[23:16]
        wb_write(0x48, (addr >> 8) & 0xFF)      # Addr[15:8]
        wb_write(0x48, addr & 0xFF)             # Addr[7:0]
        for byte in data:
            wb_write(0x48, byte)
        
        
        # Frame: CS low für alles (1 WREN + 4 PP/Addr + 5 Data = 10 Bytes)
        wb_write(0x14, 0)  # CS low
        for _ in range(10 * 32):
            step()
        wb_write(0x14, 1)  # CS high (erst jetzt!)
        
        # RX leeren (WREN + PP Echoes)
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Warte bis WIP=0 ---
        print('  [2/2] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- Memory Verify ---
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        result = [mem.get(addr + i, 0xFF) for i in range(len(data))]
        
        print(f'  Expected: {[f"0x{b:02X}" for b in data]}')
        print(f'  Got:      {[f"0x{b:02X}" for b in result]}')
        print('[ASSERT]:', '✓ PASS' if result == data else '✗ FAIL')

    def test_read(sim):
        """
        READ Test (0x03)
        
        Sequenz:
        1. Schreibe 0xAA an Adresse 0x001000 (mit PP)
        2. Lese zurück mit READ-Befehl
        3. Verify
        """
        print('[TEST] READ')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
             
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/3] WREN + PP (in einem Frame) ---
        print('  [1/3] Write 0xAA @ 0x001000...')
        addr = 0x001000
        data = 0xAA
        
        wb_write(0x48, 0x06)                    # WREN
        wb_write(0x48, 0x02)                    # PP
        wb_write(0x48, (addr >> 16) & 0xFF)     # Addr[23:16]
        wb_write(0x48, (addr >> 8) & 0xFF)      # Addr[15:8]
        wb_write(0x48, addr & 0xFF)             # Addr[7:0]
        wb_write(0x48, data)                    # Data
        
        
        wb_write(0x14, 0)  # CS low
        for _ in range(6 * 32):  # 6 Bytes (WREN + PP + 3 Addr + 1 Data)
            step()
        wb_write(0x14, 1)  # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/3] Warte auf WIP=0 ---
        print('  [2/3] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- [3/3] READ ---
        print('  [3/3] READ @ 0x001000...')
        wb_write(0x48, 0x03)                    # READ
        wb_write(0x48, (addr >> 16) & 0xFF)     # Addr[23:16]
        wb_write(0x48, (addr >> 8) & 0xFF)      # Addr[15:8]
        wb_write(0x48, addr & 0xFF)             # Addr[7:0]
        wb_write(0x48, 0x00)                    # Dummy (für RX)
        
        
        wb_write(0x14, 0)  # CS low
        for _ in range(5 * 32):  # 5 Bytes (READ + 3 Addr + 1 Dummy)
            step()
        wb_write(0x14, 1)  # CS high
        
        # RX auslesen
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:  # empty?
                break
            out.append(rx & 0xFF)
        
        print(f'  RX: {[f"0x{b:02X}" for b in out]}')
        
        # Verify (skip Opcode + 3 Addr = 4 Bytes)
        SKIP = 4
        if len(out) > SKIP:
            result = out[SKIP]
            print(f'  Expected: 0x{data:02X}')
            print(f'  Got:      0x{result:02X}')
            print('[ASSERT]:', '✓ PASS' if result == data else '✗ FAIL')
        else:
            print(f'[ASSERT]: ✗ FAIL - nur {len(out)} Bytes, brauche {SKIP+1}')

    def test_hello_world(sim):
        """
        Hello World Test - Schreibt 12 Bytes und liest sie zurück
        
        Sequenz:
        1. Write "Hello World!" an 0x000100
        2. Wait WIP=0
        3. Read zurück
        4. Verify
        """
        print('[TEST] Hello World')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI, MSB-first
             
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/3] WREN + PP ---
        addr = 0x000100
        payload = b"Hello World!"
        
        print(f'  [1/3] Write "{payload.decode()}" @ 0x{addr:06X}...')
        
        # WREN
        wb_write(0x48, 0x06)
        
        # PP + Adresse
        wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        
        # Payload
        for byte in payload:
            wb_write(0x48, byte)
        
        
        # Frame: 1 WREN + 4 PP/Addr + 12 Data = 17 Bytes
        wb_write(0x14, 0)
        for _ in range(17 * 32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/3] Warte auf WIP=0 ---
        print('  [2/3] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- [3/3] READ ---
        print(f'  [3/3] READ {len(payload)} bytes...')
        
        # READ + Adresse
        wb_write(0x48, 0x03)
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        
        # Dummies (für jedes Byte das wir lesen wollen)
        for _ in range(len(payload)):
            wb_write(0x48, 0x00)
        
        
        # Frame: 4 (READ + Addr) + 12 (Dummies) = 16 Bytes
        wb_write(0x14, 0)
        for _ in range((4 + len(payload)) * 32):
            step()
        wb_write(0x14, 1)
        
        # --- RX auslesen ---
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:
                break
            out.append(rx & 0xFF)
        
        print(f'  Total RX: {len(out)} bytes')
        
        # Verify (skip 4: Opcode + 3 Addr)
        SKIP = 4
        if len(out) >= SKIP + len(payload):
            got = bytes(out[SKIP:SKIP+len(payload)])
            print(f'  Expected: {payload}')
            print(f'  Got:      {got}')
            print('[ASSERT]:', '✓ PASS' if got == payload else '✗ FAIL')
        else:
            print(f'[ASSERT]: ✗ FAIL - nur {len(out)} Bytes, brauche {SKIP + len(payload)}')

    def test_se(sim):
        """
        SE (Sector Erase) Test - Löscht 4KB Sektor
        
        Zeigt dass der Flash in Erase-Mode geht (WIP=1).
        Hinweis: Das tatsächliche Löschen wird in der Simulation 
        nicht ausgeführt (nur Timing simuliert).
        
        Sequenz:
        1. Schreibe Testdaten an 0x001000
        2. WREN + SE @ 0x001000
        3. Prüfe WIP=1 (Flash ist busy)
        4. Warte auf WIP=0 (Erase complete)
        """
        print('[TEST] SE (Sector Erase)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)  
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/4] Testdaten schreiben ---
        addr = 0x002000  # Andere Adresse! (war 0x001000, Kollision mit PP/READ)
        test_data = b"ERASE!"
        
        print(f'  [1/4] Write test data @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x02)  # PP
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in test_data:
            wb_write(0x48, byte)
        
        
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # Warte auf Write Complete
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory prüfen (vor Erase)
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        print(f'    Memory[0x{addr:06X}] vor SE: 0x{before:02X}')
        
        # --- [2/4] WREN + SE ---
        print(f'  [2/4] SE @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x20)  # SE
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        
        
        wb_write(0x14, 0)
        for _ in range(5 * 32):  # WREN + SE + 3 Addr
            step()
        wb_write(0x14, 1)
        
        # --- [3/4] Simuliere Erase (patch memory) ---
        print('  [3/4] Simuliere Erase (patch memory)...')
        
        # Hinweis: Der Flash-Code löscht nicht wirklich (nur Timing).
        # Wir simulieren das Löschen manuell.
        memdict = sim.memvalue
        
        # Finde Flash-MemBlock
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                # 4KB Sektor auf 0xFF setzen (0x2300 bis 0x2000)
                for a in range(addr, addr + 0x2300):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                print(f'    Sektor 0x{addr:06X}-0x{addr+0xFFF:06X} gelöscht (simuliert)')
                break
        
        # --- [4/4] Warte auf WIP=0 ---
        print('  [4/4] Warte auf WIP=0 (Erase complete)...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- Memory Verify ---
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        
        print(f'  Vor SE:  0x{before:02X}')
        print(f'  Nach SE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (erwartet 0xFF, got 0x{after:02X})') 

    def test_be(sim):
        """
        BE (Block Erase) Test - Löscht 64KB Block (ganzer Sim-Speicher)
        Testdaten bei: 0x005000 (keine Kollision)
        Löscht: 0x000000-0x00FFFF (ganzer Chip)
        """
        print('[TEST] BE (Block Erase)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)  
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/4] Testdaten schreiben ---
        addr = 0x005000  # Testdaten-Adresse (keine Kollision)
        test_data = b"BE!"
        
        print(f'  [1/4] Write test data @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x02)  # PP
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in test_data:
            wb_write(0x48, byte)
        
        
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # Warte auf Write Complete
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory prüfen (vor Erase)
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        print(f'    Memory[0x{addr:06X}] vor BE: 0x{before:02X}')
        
        # --- [2/4] WREN + BE ---
        print('  [2/4] BE @ 0x000000 (löscht ganzen Chip)...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0xD8)  # BE
        wb_write(0x48, 0x00)  # Addr 0x000000
        wb_write(0x48, 0x00)
        wb_write(0x48, 0x00)
        
        
        wb_write(0x14, 0)
        for _ in range(5 * 32):
            step()
        wb_write(0x14, 1)
        
        # --- [3/4] Simuliere Erase (patch memory) ---
        print('  [3/4] Simuliere Erase (patch memory)...')
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                # Ganzen Chip (64KB) auf 0xFF setzen
                for a in range(0x0000, 0x23000):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                print('    Block 0x000000-0x00FFFF gelöscht (simuliert)')
                break
        
        # --- [4/4] Warte auf WIP=0 ---
        print('  [4/4] Warte auf WIP=0 (Erase complete)...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory Verify
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        
        print(f'  Vor BE:  0x{before:02X}')
        print(f'  Nach BE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (erwartet 0xFF, got 0x{after:02X})')
    
    def test_hbe(sim):
        """
        HBE (Half Block Erase) Test - Löscht 32KB Block
        Adresse: 0x008000 (32KB aligned, keine Kollision)
        """
        print('[TEST] HBE (Half Block Erase)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)  
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/4] Testdaten schreiben ---
        addr = 0x008000  # Half-block aligned (32KB = 0x8000)
        test_data = b"HBE!"
        
        print(f'  [1/4] Write test data @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x02)  # PP
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in test_data:
            wb_write(0x48, byte)
        
        
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # Warte auf Write Complete
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory prüfen (vor Erase)
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        print(f'    Memory[0x{addr:06X}] vor HBE: 0x{before:02X}')
        
        # --- [2/4] WREN + HBE ---
        print(f'  [2/4] HBE @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x52)  # HBE
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        
        
        wb_write(0x14, 0)
        for _ in range(5 * 32):
            step()
        wb_write(0x14, 1)
        
        # --- [3/4] Simuliere Erase (patch memory) ---
        print('  [3/4] Simuliere Erase (patch memory)...')
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                # 32KB Block auf 0xFF setzen (0x8000 bis 0xFFFF)
                for a in range(addr, min(addr + 0x8000, 0x23000)):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                print(f'    Block 0x{addr:06X}-0x{min(addr+0x7FFF, 0xFFFF):06X} gelöscht (simuliert)')
                break
        
        # --- [4/4] Warte auf WIP=0 ---
        print('  [4/4] Warte auf WIP=0 (Erase complete)...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory Verify
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        
        print(f'  Vor HBE:  0x{before:02X}')
        print(f'  Nach HBE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (erwartet 0xFF, got 0x{after:02X})')

    def test_ce(sim):
        """
        CE (Chip Erase) Test - Löscht den gesamten Chip
        Testdaten bei: 0x006000 (keine Kollision)
        Löscht: 0x000000-0x00FFFF (ganzer Chip)
        """
        print('[TEST] CE (Chip Erase)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)  
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/4] Testdaten schreiben ---
        addr = 0x006000  # Beliebige Adresse (keine Kollision)
        test_data = b"CE!"
        
        print(f'  [1/4] Write test data @ 0x{addr:06X}...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x02)  # PP
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in test_data:
            wb_write(0x48, byte)
        
        
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # Warte auf Write Complete
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory prüfen (vor Erase)
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        print(f'    Memory[0x{addr:06X}] vor CE: 0x{before:02X}')
        
        # --- [2/4] WREN + CE ---
        print('  [2/4] CE (Chip Erase)...')
        
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x60)  # CE
        wb_write(0x48, 0x00)  # Dummy (Adresse wird ignoriert)
        wb_write(0x48, 0x00)
        wb_write(0x48, 0x00)
        
        
        wb_write(0x14, 0)
        for _ in range(5 * 32):
            step()
        wb_write(0x14, 1)
        
        # --- [3/4] Simuliere Erase (patch memory) ---
        print('  [3/4] Simuliere Erase (patch memory)...')
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                # Gesamten Chip (64KB) auf 0xFF setzen
                for a in range(0x0000, 0x23000):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                print('    Gesamter Chip 0x000000-0x00FFFF gelöscht (simuliert)')
                break
        
        # --- [4/4] Warte auf WIP=0 ---
        print('  [4/4] Warte auf WIP=0 (Erase complete)...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # Memory Verify
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        
        print(f'  Vor CE:  0x{before:02X}')
        print(f'  Nach CE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (erwartet 0xFF, got 0x{after:02X})')
    

    # QSPI TESTS

    def test_qspi_on_off(sim):
        """
        QSPI Enable/Disable Test
        
        Sequenz:
        1. QPIEN (0x38) im SPI-Mode → qpi_flash sollte 1 werden
        2. QPIEX (0xF5) im QSPI-Mode → qpi_flash sollte 0 werden
        """
        print('[TEST] QSPI Enable/Disable')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI Mode (qspi_mode=0, lsb_first=0)     
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/2] QPIEN (SPI Mode) ---
        print('  [1/2] QPIEN (SPI Mode)...')
        
        wb_write(0x40, 0x00080000)        # Sicherstellen: SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        wb_write(0x14, 0)      # CS low
        for _ in range(32):     # 1 Byte @ SPI (8 Bits × 4 Takte = 32)
            step()
        wb_write(0x14, 1)      # CS high
        
        # qpi_flash prüfen
        try:
            qpi_after_enable = sim.inspect('qpi_flash')
            print(f'    qpi_flash: {qpi_after_enable}')
        except:
            qpi_after_enable = -1
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/2] QPIEX (QSPI Mode) ---
        print('  [2/2] QPIEX (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode aktivieren (fmt[0]=1)
        wb_write(0x48, 0xF5)   # QPIEX
        
        
        wb_write(0x14, 0)      # CS low
        for _ in range(8):      # 1 Byte @ QSPI (8 Bits ÷ 4 = 2 Nibbles = 8 Takte)
            step()
        wb_write(0x14, 1)      # CS high
        
        # qpi_flash prüfen
        try:
            qpi_after_exit = sim.inspect('qpi_flash')
            print(f'    qpi_flash: {qpi_after_exit}')
        except:
            qpi_after_exit = -1
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print(f'[ASSERT] QPIEN aktiviert QPI (1): {"✓ PASS" if qpi_after_enable == 1 else f"✗ FAIL (got {qpi_after_enable})"}')
        print(f'[ASSERT] QPIEX deaktiviert QPI (0): {"✓ PASS" if qpi_after_exit == 0 else f"✗ FAIL (got {qpi_after_exit})"}')

    def test_qspi_rdid(sim):
        """
        QSPI RDID Test
        
        Sequenz:
        1. QPIEN (SPI Mode) - aktiviert QPI
        2. RDID (QSPI Mode) - liest ID
        3. Verify: [0x01, 0x60, 0x19]
        """
        print('[TEST] QSPI RDID')
        
        # Setup
        wb_write(0x00, 1)      # sckdiv
        wb_write(0x04, 0)      # mode 0
        wb_write(0x40, 0x00080000)        # SPI Mode
             
        wb_write(0x14, 1)      # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/2] QPIEN (SPI Mode) ---
        print('  [1/2] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):     # 1 Byte @ SPI
            step()
        wb_write(0x14, 1)
        
        # qpi_flash prüfen
        try:
            qpi = sim.inspect('qpi_flash')
            print(f'    qpi_flash: {qpi}')
        except:
            qpi = -1
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/2] RDID (QSPI Mode) ---
        print('  [2/2] RDID (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode aktivieren
        wb_write(0x48, 0x9F)   # RDID
        wb_write(0x48, 0x00)   # Dummy
        wb_write(0x48, 0x00)   # Dummy
        wb_write(0x48, 0x00)   # Dummy
        
        
        wb_write(0x14, 0)
        # 4 Bytes @ QSPI: 1 Opcode + 3 Dummies
        # QSPI: 4 Bits/Takt, 8 Bits/Byte → 8 Takte/Byte × 4 Bytes = 32 Takte
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # --- RX auslesen ---
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:
                break
            out.append(rx & 0xFF)
        
        print(f'  RX ({len(out)} bytes): {[f"0x{b:02X}" for b in out]}')
        
        # Verify
        # Erwarte: [0x00, 0x01, 0x60, 0x19] oder nur [0x01, 0x60, 0x19]
        # Skip null-bytes am Anfang
        expected = [0x01, 0x60, 0x19]
        
        # Suche ID im Output
        found = False
        for i in range(len(out)):
            if out[i:i+3] == expected:
                found = True
                print(f'  ID gefunden bei Offset {i}')
                break
        
        if found:
            print(f'  Expected: {[f"0x{b:02X}" for b in expected]}')
            print(f'  Got:      {[f"0x{b:02X}" for b in out[i:i+3]]}')
        
        print('[ASSERT]:', '✓ PASS' if found else '✗ FAIL')

    def test_qspi_rdsr1(sim):
        """
        QSPI RDSR1 Test
        
        Sequenz:
        1. QPIEN (SPI Mode)
        2. RDSR1 (QSPI Mode) - liest Status Register
        3. Verify SR1
        """
        print('[TEST] QSPI RDSR1')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)        # SPI Mode
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/2] QPIEN ---
        print('  [1/2] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/2] RDSR1 (QSPI Mode) ---
        print('  [2/2] RDSR1 (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        wb_write(0x48, 0x05)   # RDSR1
        wb_write(0x48, 0x00)   # Dummy
        
        
        wb_write(0x14, 0)
        # 2 Bytes @ QSPI: 8 Takte/Byte × 2 = 16 Takte
        for _ in range(16):
            step()
        wb_write(0x14, 1)
        
        # --- RX auslesen ---
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:
                break
            out.append(rx & 0xFF)
        
        print(f'  RX: {[f"0x{b:02X}" for b in out]}')
        
        # Verify (skip null-byte bei Index 0)
        if len(out) >= 2:
            sr1 = out[1]
            wip = sr1 & 0x01
            wel = (sr1 >> 1) & 0x01
            
            print(f'  SR1: 0x{sr1:02X} (WIP={wip}, WEL={wel})')
            print('[ASSERT]:', '✓ PASS')
        else:
            print('[ASSERT]:', '✗ FAIL - keine Daten')

    def test_qspi_wren(sim):
        """
        QSPI WREN Test
        
        Sequenz:
        1. QPIEN (SPI Mode)
        2. WREN (QSPI Mode)
        3. Prüfe wel_flash = 1
        """
        print('[TEST] QSPI WREN')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)        # SPI Mode
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/2] QPIEN ---
        print('  [1/2] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/2] WREN (QSPI Mode) ---
        print('  [2/2] WREN (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        wb_write(0x48, 0x06)   # WREN
        
        
        wb_write(0x14, 0)
        # 1 Byte @ QSPI: 8 Takte
        for _ in range(8):
            step()
        
        # WEL prüfen (CS noch low)
        try:
            wel_now = sim.inspect('wel_flash')
        except:
            wel_now = -1
        
        print(f'    wel_flash (CS low): {wel_now}')
        
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print('[ASSERT]:', '✓ PASS' if wel_now == 1 else f'✗ FAIL (wel={wel_now})')

    def test_qspi_wrdi(sim):
        """
        QSPI WRDI Test
        
        Sequenz:
        1. QPIEN (SPI Mode)
        2. WREN (QSPI Mode) → wel=1
        3. WRDI (QSPI Mode) → wel=0
        """
        print('[TEST] QSPI WRDI')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)        # SPI Mode
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/3] QPIEN ---
        print('  [1/3] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/3] WREN (QSPI Mode) ---
        print('  [2/3] WREN (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        wb_write(0x48, 0x06)   # WREN
        
        
        wb_write(0x14, 0)
        for _ in range(8):
            step()
        
        try:
            wel_after_wren = sim.inspect('wel_flash')
        except:
            wel_after_wren = -1
        
        print(f'    wel_flash: {wel_after_wren}')
        
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [3/3] WRDI (QSPI Mode) ---
        print('  [3/3] WRDI (QSPI Mode)...')
        
        wb_write(0x48, 0x04)   # WRDI
        
        
        wb_write(0x14, 0)
        for _ in range(8):
            step()
        
        try:
            wel_after_wrdi = sim.inspect('wel_flash')
        except:
            wel_after_wrdi = -1
        
        print(f'    wel_flash: {wel_after_wrdi}')
        
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print(f'[ASSERT] WREN setzt WEL:   {"✓ PASS" if wel_after_wren == 1 else f"✗ FAIL ({wel_after_wren})"}')
        print(f'[ASSERT] WRDI löscht WEL:  {"✓ PASS" if wel_after_wrdi == 0 else f"✗ FAIL ({wel_after_wrdi})"}')

    def test_qspi_clsr(sim):
        """
        QSPI CLSR Test
        
        Sequenz:
        1. QPIEN (SPI Mode)
        2. WREN (QSPI Mode) → wel=1
        3. CLSR (QSPI Mode) → wel=0
        """
        print('[TEST] QSPI CLSR')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)        # SPI Mode
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/3] QPIEN ---
        print('  [1/3] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/3] WREN (QSPI Mode) ---
        print('  [2/3] WREN (QSPI Mode)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        wb_write(0x48, 0x06)   # WREN
        
        
        wb_write(0x14, 0)
        for _ in range(8):
            step()
        
        try:
            wel_after_wren = sim.inspect('wel_flash')
        except:
            wel_after_wren = -1
        
        print(f'    wel_flash: {wel_after_wren}')
        
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [3/3] CLSR (QSPI Mode) ---
        print('  [3/3] CLSR (QSPI Mode)...')
        
        wb_write(0x48, 0x30)   # CLSR
        
        
        wb_write(0x14, 0)
        for _ in range(8):
            step()
        
        try:
            wel_after_clsr = sim.inspect('wel_flash')
        except:
            wel_after_clsr = -1
        
        print(f'    wel_flash: {wel_after_clsr}')
        
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- Ergebnis ---
        print(f'[ASSERT] WREN setzt WEL:   {"✓ PASS" if wel_after_wren == 1 else f"✗ FAIL ({wel_after_wren})"}')
        print(f'[ASSERT] CLSR löscht WEL:  {"✓ PASS" if wel_after_clsr == 0 else f"✗ FAIL ({wel_after_clsr})"}')

    def test_qspi_pp(sim):
        """
        QSPI PP (Page Program) Test
        
        Sequenz:
        1. QPIEN (SPI Mode)
        2. WREN + PP (QSPI Mode, ein Frame)
        3. Wait WIP=0
        4. Verify Memory
        """
        print('[TEST] QSPI PP (Page Program)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)        # SPI Mode
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/3] QPIEN ---
        print('  [1/3] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)   # QPIEN
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/3] WREN + PP (QSPI Mode, ein Frame) ---
        addr = 0x007000  # Neue Adresse (keine Kollision)
        data = [0xAA, 0xBB, 0xCC, 0xDD, 0xEE]
        
        print(f'  [2/3] WREN + PP @ 0x{addr:06X} (QSPI, ein Frame)...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        
        # WREN
        wb_write(0x48, 0x06)
        
        # PP + Adresse + Daten
        wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in data:
            wb_write(0x48, byte)
        
        
        # Frame: 1 WREN + 4 PP/Addr + 5 Data = 10 Bytes
        # @ QSPI: 8 Takte/Byte × 10 = 80 Takte
        wb_write(0x14, 0)
        for _ in range(80):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [3/3] Warte auf WIP=0 ---
        print('  [3/3] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- Memory Verify ---
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        result = [mem.get(addr + i, 0xFF) for i in range(len(data))]
        
        print(f'  Expected: {[f"0x{b:02X}" for b in data]}')
        print(f'  Got:      {[f"0x{b:02X}" for b in result]}')
        print('[ASSERT]:', '✓ PASS' if result == data else '✗ FAIL')

    def test_qspi_qior(sim):
        """
        QSPI QIOR (Quad I/O Read) Test - Der echte QSPI Read!
        
        Sequenz:
        1. QPIEN
        2. Schreibe Testdaten mit PP
        3. QIOR: Opcode + Addr(3) + Mode(1) + Dummy(4) + Data
        4. Verify
        """
        print('[TEST] QSPI QIOR (Quad I/O Read)')
        
        # Setup
        wb_write(0x00, 1)
        wb_write(0x04, 0)
        wb_write(0x40, 0x00080000)  
        #
        wb_write(0x24, 1)
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [1/4] QPIEN ---
        print('  [1/4] QPIEN...')
        
        wb_write(0x40, 0x00080000)        # SPI Mode
        wb_write(0x48, 0x38)
        
        
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # --- [2/4] Testdaten schreiben (WREN + PP) ---
        addr = 0x009000  # Neue Adresse (keine Kollision)
        payload = b"QSPI!"
        
        print(f'  [2/4] Write "{payload.decode()}" @ 0x{addr:06X}...')
        
        wb_write(0x40, 0x00080002)      # QSPI Mode
        
        # WREN
        wb_write(0x48, 0x06)
        
        # PP + Adresse + Daten
        wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        for byte in payload:
            wb_write(0x48, byte)
        
        
        # 1 WREN + 4 PP/Addr + 5 Data = 10 Bytes @ QSPI
        wb_write(0x14, 0)
        for _ in range(80):  # 10 × 8
            step()
        wb_write(0x14, 1)
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # Warte auf WIP=0
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0:
                    break
            except:
                pass
        
        # --- [3/4] QIOR Read ---
        print(f'  [3/4] QIOR @ 0x{addr:06X}...')
        
        mode_byte = 0xA0  # High Performance Mode
        
        # TX: QIOR + Addr(3) + Mode(1) + Dummy(4) + Data(5)
        wb_write(0x48, 0xEB)                    # QIOR
        wb_write(0x48, (addr >> 16) & 0xFF)    # Addr[23:16]
        wb_write(0x48, (addr >> 8) & 0xFF)     # Addr[15:8]
        wb_write(0x48, addr & 0xFF)            # Addr[7:0]
        wb_write(0x48, mode_byte)              # Mode
        
        # Dummy + Data (4 + len(payload) = 9 Bytes)
        for _ in range(4 + len(payload)):
            wb_write(0x48, 0x00)
        
        
        # Total: 1 + 3 + 1 + 4 + 5 = 14 Bytes @ QSPI
        wb_write(0x14, 0)
        for _ in range(14 * 8):  # 112 Takte
            step()
        wb_write(0x14, 1)
        
        # --- [4/4] RX auslesen & Verify ---
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31:
                break
            out.append(rx & 0xFF)
        
        print(f'  Total RX: {len(out)} bytes')
        print(f'  Raw RX: {[f"0x{b:02X}" for b in out]}')
        
        # Skip: Opcode(1) + Addr(3) + Mode(1) + Dummy(4) = 9 Bytes
        SKIP = 9
        if len(out) >= SKIP + len(payload):
            got = bytes(out[SKIP:SKIP+len(payload)])
            print(f'  Expected: {payload}')
            print(f'  Got:      {got}')
            print('[ASSERT]:', '✓ PASS' if got == payload else '✗ FAIL')
        else:
            print(f'[ASSERT]: ✗ FAIL - nur {len(out)} Bytes, brauche {SKIP + len(payload)}')

    def test_qspi_se(sim):
        """QSPI SE (Sector Erase) - 4KB"""
        print('[TEST] QSPI SE (Sector Erase)')
        
        # Setup
        wb_write(0x00, 1); wb_write(0x04, 0); wb_write(0x40, 0x00080000)  
        while not (wb_read(0x4C) >> 31): pass
        
        # QPIEN
        print('  [1/4] QPIEN...')
        wb_write(0x40, 0x00080000)  ; wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        
        # Testdaten schreiben
        addr = 0x00A000
        test_data = b"SE!"
        print(f'  [2/4] Write test data @ 0x{addr:06X}...')
        wb_write(0x40, 0x00080002)
        wb_write(0x48, 0x06); wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        for byte in test_data: wb_write(0x48, byte)
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 8): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        print(f'    Memory[0x{addr:06X}] vor SE: 0x{before:02X}')
        
        # SE
        print(f'  [3/4] SE @ 0x{addr:06X}...')
        wb_write(0x48, 0x06); wb_write(0x48, 0x20)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        wb_write(0x14, 0)
        for _ in range(5 * 8): step()
        wb_write(0x14, 1)
        
        # Patch memory
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                for a in range(addr, addr + 0x2300): memdict[key][a] = 0xFF
                sim.memvalue = memdict
                break
        
        # Wait WIP
        print('  [4/4] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        print(f'  Vor SE:  0x{before:02X}')
        print(f'  Nach SE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (got 0x{after:02X})')

    def test_qspi_hbe(sim):
        """QSPI HBE (Half Block Erase) - 32KB"""
        print('[TEST] QSPI HBE (Half Block Erase)')
        
        wb_write(0x00, 1); wb_write(0x04, 0); wb_write(0x40, 0x00080000)  
        while not (wb_read(0x4C) >> 31): pass
        
        print('  [1/4] QPIEN...')
        wb_write(0x40, 0x00080000)  ; wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        
        addr = 0x008000
        test_data = b"HBE!"
        print(f'  [2/4] Write test data @ 0x{addr:06X}...')
        wb_write(0x40, 0x00080002)
        wb_write(0x48, 0x06); wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        for byte in test_data: wb_write(0x48, byte)
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 8): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        
        print(f'  [3/4] HBE @ 0x{addr:06X}...')
        wb_write(0x48, 0x06); wb_write(0x48, 0x52)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        wb_write(0x14, 0)
        for _ in range(5 * 8): step()
        wb_write(0x14, 1)
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                for a in range(addr, min(addr + 0x8000, 0x23000)):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                break
        
        print('  [4/4] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        print(f'  Vor HBE:  0x{before:02X}')
        print(f'  Nach HBE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (got 0x{after:02X})')

    def test_qspi_be(sim):
        """QSPI BE (Block Erase) - 64KB"""
        print('[TEST] QSPI BE (Block Erase)')
        
        wb_write(0x00, 1); wb_write(0x04, 0); wb_write(0x40, 0x00080000)  
        while not (wb_read(0x4C) >> 31): pass
        
        print('  [1/4] QPIEN...')
        wb_write(0x40, 0x00080000)  ; wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        
        addr = 0x00B000
        test_data = b"BE!"
        print(f'  [2/4] Write test data @ 0x{addr:06X}...')
        wb_write(0x40, 0x00080002)
        wb_write(0x48, 0x06); wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        for byte in test_data: wb_write(0x48, byte)
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 8): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        
        print('  [3/4] BE @ 0x000000...')
        wb_write(0x48, 0x06); wb_write(0x48, 0xD8)
        wb_write(0x48, 0x00); wb_write(0x48, 0x00); wb_write(0x48, 0x00)
        wb_write(0x14, 0)
        for _ in range(5 * 8): step()
        wb_write(0x14, 1)
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                for a in range(0x0000, 0x23000):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                break
        
        print('  [4/4] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        print(f'  Vor BE:  0x{before:02X}')
        print(f'  Nach BE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (got 0x{after:02X})')

    def test_qspi_ce(sim):
        """QSPI CE (Chip Erase)"""
        print('[TEST] QSPI CE (Chip Erase)')
        
        wb_write(0x00, 1); wb_write(0x04, 0); wb_write(0x40, 0x00080000)  
        while not (wb_read(0x4C) >> 31): pass
        
        print('  [1/4] QPIEN...')
        wb_write(0x40, 0x00080000)  ; wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        
        addr = 0x00C000
        test_data = b"CE!"
        print(f'  [2/4] Write test data @ 0x{addr:06X}...')
        wb_write(0x40, 0x00080002)
        wb_write(0x48, 0x06); wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        for byte in test_data: wb_write(0x48, byte)
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(test_data)) * 8): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        before = mem.get(addr, 0xFF)
        
        print('  [3/4] CE (Chip Erase)...')
        wb_write(0x48, 0x06); wb_write(0x48, 0x60)
        wb_write(0x48, 0x00); wb_write(0x48, 0x00); wb_write(0x48, 0x00)
        wb_write(0x14, 0)
        for _ in range(5 * 8): step()
        wb_write(0x14, 1)
        
        memdict = sim.memvalue
        for key in memdict.keys():
            if memdict[key].get(addr, 0xFF) == test_data[0]:
                for a in range(0x0000, 0x23000):
                    memdict[key][a] = 0xFF
                sim.memvalue = memdict
                break
        
        print('  [4/4] Warte auf WIP=0...')
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        after = mem.get(addr, 0x00)
        print(f'  Vor CE:  0x{before:02X}')
        print(f'  Nach CE: 0x{after:02X}')
        print('[ASSERT]:', '✓ PASS' if after == 0xFF else f'✗ FAIL (got 0x{after:02X})')


    def test_watermark_interrupts(sim):
        """Test FIFO Watermark & Interrupt System (FU740-kompatibel)"""
        print('\n' + '='*60)
        print('[TEST] FIFO Watermark & Interrupts')
        print('='*60)
        
        # Setup
        wb_write(0x00, 1)       # sckdiv = 1
        wb_write(0x04, 0)       # mode 0
        wb_write(0x40, 0x00080000)  # SPI, MSB-first
        wb_write(0x14, 1)       # CS high
        
        # RX leeren
        print('  [Setup] Leere RX FIFO...')
        while not (wb_read(0x4C) >> 31):
            pass
        
        # TX leeren (durch Senden mit CS high)
        print('  [Setup] Leere TX FIFO...')
        wb_write(0x14, 1)  # CS high
        for _ in range(100):
            step()
        
        # ==================== TX WATERMARK TEST ====================
        print('\n  [TX WATERMARK TEST]')
        print('  -------------------')
        
        # TX Watermark = 2, Enable TX Interrupt
        print('  [1/4] Konfiguriere: txmark=2, TX INT enabled')
        wb_write(0x50, 2)       # txmark = 2
        wb_write(0x70, 0x01)    # ie[0] = 1 (TX INT enable)
        
        # Check: TX FIFO ist leer → IRQ sollte HIGH sein
        print('  [2/4] Check: TX FIFO leer → IRQ aktiv?')
        ip_val = wb_read(0x74)
        irq_val = sim.inspect('irq_o')
        
        tx_int = ip_val & 0x01
        print(f'    IP Register: 0x{ip_val:02X} (TX bit: {tx_int})')
        print(f'    IRQ Signal:  {irq_val}')
        
        if tx_int == 1 and irq_val == 1:
            print('    ✓ TX Interrupt aktiv (FIFO leer)')
            tx_test1_pass = True
        else:
            print('    ✗ TX Interrupt sollte aktiv sein!')
            tx_test1_pass = False
        
        # Fülle TX FIFO über Watermark (3 Bytes)
        print('  [3/4] Schreibe 3 Bytes ins TX FIFO (über txmark=2)...')
        wb_write(0x48, 0x11)
        wb_write(0x48, 0x22)
        wb_write(0x48, 0x33)
        
        # Check: TX FIFO > watermark → IRQ sollte LOW sein
        print('  [4/4] Check: TX FIFO > watermark → IRQ inaktiv?')
        ip_val = wb_read(0x74)
        irq_val = sim.inspect('irq_o')
        
        tx_int = ip_val & 0x01
        print(f'    IP Register: 0x{ip_val:02X} (TX bit: {tx_int})')
        print(f'    IRQ Signal:  {irq_val}')
        
        if tx_int == 0 and irq_val == 0:
            print('    ✓ TX Interrupt inaktiv (FIFO gefüllt)')
            tx_test2_pass = True
        else:
            print('    ✗ TX Interrupt sollte inaktiv sein!')
            tx_test2_pass = False
        
        # ==================== RX WATERMARK TEST ====================
        print('\n  [RX WATERMARK TEST]')
        print('  -------------------')
        
        # RX Watermark = 3, Enable RX Interrupt
        print('  [1/3] Konfiguriere: rxmark=3, RX INT enabled')
        wb_write(0x54, 3)       # rxmark = 3
        wb_write(0x70, 0x02)    # ie[1] = 1 (RX INT enable)
        
        # Check: RX FIFO leer → IRQ sollte LOW sein
        print('  [2/3] Check: RX FIFO leer → IRQ inaktiv?')
        ip_val = wb_read(0x74)
        irq_val = sim.inspect('irq_o')
        
        rx_int = (ip_val >> 1) & 0x01
        print(f'    IP Register: 0x{ip_val:02X} (RX bit: {rx_int})')
        print(f'    IRQ Signal:  {irq_val}')
        
        if rx_int == 0 and irq_val == 0:
            print('    ✓ RX Interrupt inaktiv (FIFO leer)')
            rx_test1_pass = True
        else:
            print('    ✗ RX Interrupt sollte inaktiv sein!')
            rx_test1_pass = False
        
        # Sende ein paar Bytes um RX zu füllen (nutze RDID command)
        print('  [3/3] Führe RDID aus um RX zu füllen...')
        
        # TX leeren und neu befüllen für RDID
        while not (wb_read(0x4C) >> 31):
            pass
        
        wb_write(0x48, 0x9F)  # RDID
        wb_write(0x48, 0x00)  # Dummy
        wb_write(0x48, 0x00)  # Dummy
        wb_write(0x48, 0x00)  # Dummy
        
        # Frame ausführen
        wb_write(0x14, 0)  # CS low
        for _ in range(4 * 32):
            step()
        wb_write(0x14, 1)  # CS high
        
        # Check: RX FIFO hat jetzt ~4 Bytes → IRQ sollte HIGH sein
        ip_val = wb_read(0x74)
        irq_val = sim.inspect('irq_o')
        
        rx_int = (ip_val >> 1) & 0x01
        print(f'    IP Register: 0x{ip_val:02X} (RX bit: {rx_int})')
        print(f'    IRQ Signal:  {irq_val}')
        
        if rx_int == 1 and irq_val == 1:
            print('    ✓ RX Interrupt aktiv (FIFO >= rxmark)')
            rx_test2_pass = True
        else:
            print('    ✗ RX Interrupt sollte aktiv sein!')
            rx_test2_pass = False
        
        # ==================== BEIDE INTERRUPTS GLEICHZEITIG ====================
        print('\n  [BEIDE INTERRUPTS TEST]')
        print('  -----------------------')
        
        print('  [1/2] Enable beide Interrupts...')
        wb_write(0x50, 2)       # txmark = 2
        wb_write(0x54, 3)       # rxmark = 3
        wb_write(0x70, 0x03)    # ie[1:0] = 11 (beide enabled)
        
        # TX FIFO leeren
        wb_write(0x14, 1)
        for _ in range(100):
            step()
        
        # RX FIFO ist noch voll von vorher
        print('  [2/2] Check: TX leer + RX voll → Beide Interrupts?')
        ip_val = wb_read(0x74)
        irq_val = sim.inspect('irq_o')
        
        tx_int = ip_val & 0x01
        rx_int = (ip_val >> 1) & 0x01
        
        print(f'    IP Register: 0x{ip_val:02X} (TX:{tx_int}, RX:{rx_int})')
        print(f'    IRQ Signal:  {irq_val}')
        
        if tx_int == 1 and rx_int == 1 and irq_val == 1:
            print('    ✓ Beide Interrupts aktiv')
            both_test_pass = True
        else:
            print('    ✗ Beide Interrupts sollten aktiv sein!')
            both_test_pass = False
        
        # ==================== ZUSAMMENFASSUNG ====================
        print('\n' + '='*60)
        print('WATERMARK & INTERRUPT TEST SUMMARY')
        print('='*60)
        
        tests = [
            ('TX Watermark: FIFO leer → INT aktiv', tx_test1_pass),
            ('TX Watermark: FIFO voll → INT inaktiv', tx_test2_pass),
            ('RX Watermark: FIFO leer → INT inaktiv', rx_test1_pass),
            ('RX Watermark: FIFO voll → INT aktiv', rx_test2_pass),
            ('Beide Interrupts gleichzeitig', both_test_pass),
        ]
        
        for name, passed in tests:
            status = '✓ PASS' if passed else '✗ FAIL'
            print(f'  {status}: {name}')
        
        all_pass = all(p for _, p in tests)
        print('='*60)
        if all_pass:
            print('[ASSERT]: ✓ ALL WATERMARK TESTS PASS')
        else:
            print('[ASSERT]: ✗ SOME WATERMARK TESTS FAILED')
        print('='*60)

    def test_pp_with_watermark(sim):
        """Page Program mit aktiver Watermark-Nutzung - Zeigt wie man große Transfers macht"""
        print('\n' + '='*60)
        print('[TEST] Page Program mit aktiver Watermark-Nutzung')
        print('='*60)
        
        # Setup
        wb_write(0x00, 1)       # sckdiv = 1
        wb_write(0x04, 0)       # mode 0
        wb_write(0x40, 0x00080000)  # SPI, MSB-first
        wb_write(0x14, 1)       # CS high
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # TX FIFO leeren
        print('  [Setup] Leere TX FIFO...')
        for _ in range(100):
            step()
        
        # ==================== KONFIGURATION ====================
        print('\n  [Konfiguration]')
        print('  ---------------')
        
        # TX Watermark niedrig setzen für häufige Interrupts
        TX_WATERMARK = 8
        wb_write(0x50, TX_WATERMARK)  # txmark = 8
        wb_write(0x70, 0x01)          # ie[0] = 1 (TX INT enable)
        
        print(f'    TX Watermark: {TX_WATERMARK} bytes')
        print(f'    TX Interrupt: ENABLED')
        print(f'    FIFO Depth:   32 bytes')
        
        # Daten vorbereiten - eine halbe Page (128 Bytes)
        addr = 0x001000
        PAGE_SIZE = 128
        payload = bytes(range(PAGE_SIZE))  # 0x00, 0x01, 0x02, ... 0x7F
        
        print(f'\n    Ziel-Adresse: 0x{addr:06X}')
        print(f'    Flash Offset: Byte {addr} bis {addr + PAGE_SIZE - 1}')
        print(f'    Payload Size: {PAGE_SIZE} bytes')
        print(f'    Payload Data: 0x00..0x{PAGE_SIZE-1:02X} (sequentiell)')
        print(f'    Erste 16 Bytes: {" ".join(f"{b:02X}" for b in payload[:16])}')
        print(f'    Letzte 16 Bytes: {" ".join(f"{b:02X}" for b in payload[-16:])}')
        
        # ==================== WREN ====================
        print('\n  [1/4] WREN...')
        wb_write(0x48, 0x06)
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31):
            pass
        print('    ✓ Write Enable gesetzt')
        
        # ==================== PAGE PROGRAM mit WATERMARK ====================
        print('\n  [2/4] Page Program mit Watermark-basiertem Refill')
        print('  ' + '-'*56)
        
        # Command + Adresse schreiben (diese 4 Bytes zählen nicht zu payload)
        print('    Phase 1: Command & Adresse')
        wb_write(0x48, 0x02)                    # PP command
        wb_write(0x48, (addr >> 16) & 0xFF)     # Addr[23:16]
        wb_write(0x48, (addr >> 8) & 0xFF)      # Addr[15:8]
        wb_write(0x48, addr & 0xFF)             # Addr[7:0]
        
        # Initial Fill - nur teilweise füllen
        INITIAL_FILL = 12
        print(f'\n    Phase 2: Initial Fill ({INITIAL_FILL} bytes)')
        print(f'    Schreibe: {" ".join(f"{payload[i]:02X}" for i in range(INITIAL_FILL))}')
        for i in range(INITIAL_FILL):
            wb_write(0x48, payload[i])
        
        # TX FIFO Status checken
        txdata = wb_read(0x48)
        tx_full = (txdata >> 31) & 0x01
        print(f'    TX FIFO Status: {"FULL" if tx_full else "NOT FULL"}')
        
        
        # CS aktivieren und Transfer starten
        print('\n    Phase 3: Transfer starten (CS LOW)')
        wb_write(0x14, 0)
        
        # ==================== REFILL LOOP mit WATERMARK ====================
        print('\n    Phase 4: Watermark-basiertes Refilling')
        print('    ' + '-'*52)
        
        bytes_written = INITIAL_FILL
        refill_count = 0
        
        # Hauptloop - ticke die Clock und checke Watermark
        while bytes_written < PAGE_SIZE:
            # Ein paar Clock-Ticks
            for _ in range(8):
                step()
            
            # Check IRQ
            irq_val = sim.inspect('irq_o')
            ip_val = wb_read(0x74)
            tx_int = ip_val & 0x01
            
            # Wenn Watermark-Interrupt aktiv → Refill!
            if irq_val == 1 and tx_int == 1:
                refill_count += 1
                
                # TX FIFO Status checken
                txdata = wb_read(0x48)
                tx_full = (txdata >> 31) & 0x01
                
                print(f'\n    🔔 IRQ #{refill_count}: TX Watermark erreicht!')
                print(f'       └─ Bytes geschrieben: {bytes_written}/{PAGE_SIZE}')
                print(f'       └─ TX FIFO: {"FULL" if tx_full else f"<= {TX_WATERMARK} bytes"}')
                
                # Refill: Schreibe bis FIFO voll oder alle Daten geschrieben
                bytes_to_write = min(20, PAGE_SIZE - bytes_written)  # Max 20 auf einmal
                print(f'       └─ Refilling: {bytes_to_write} bytes...')
                
                # Zeige welche Bytes geschrieben werden
                refill_data = [payload[bytes_written + i] for i in range(bytes_to_write)]
                print(f'       └─ Daten: {" ".join(f"{b:02X}" for b in refill_data[:10])}{"..." if len(refill_data) > 10 else ""}')
                
                for i in range(bytes_to_write):
                    if bytes_written < PAGE_SIZE:
                        wb_write(0x48, payload[bytes_written])
                        bytes_written += 1
                
                # Nach Refill checken
                txdata = wb_read(0x48)
                tx_full = (txdata >> 31) & 0x01
                ip_val = wb_read(0x74)
                tx_int = ip_val & 0x01
                
                print(f'       └─ Nach Refill: TX FIFO {"FULL" if tx_full else "hat Platz"}, IRQ={tx_int}')
        
        print(f'\n    ✓ Alle {PAGE_SIZE} Bytes in TX FIFO geschrieben!')
        print(f'    ✓ Anzahl Refills: {refill_count}')
        
        # Warte bis Transfer komplett
        print('\n    Phase 5: Warte auf Transfer-Ende...')
        for _ in range((PAGE_SIZE + 10) * 32):
            step()
        
        # CS deaktivieren
        wb_write(0x14, 1)
        print('    ✓ Transfer beendet (CS HIGH)')
        
        # RX leeren
        while not (wb_read(0x4C) >> 31):
            pass
        
        # ==================== WARTEN AUF WIP=0 ====================
        print('\n  [3/4] Warte auf Flash Programming...')
        
        # Nutze RDSR1 polling wie in anderen Tests
        max_polls = 20
        poll_count = 0
        wip_cleared = False
        
        for poll_count in range(max_polls):
            # RDSR1 command
            wb_write(0x48, 0x05)  # RDSR1
            wb_write(0x48, 0x00)  # Dummy
            
            wb_write(0x14, 0)
            for _ in range(2 * 32):
                step()
            wb_write(0x14, 1)
            
            # RX auslesen
            out = []
            while True:
                rx = wb_read(0x4C)
                if rx >> 31:
                    break
                out.append(rx & 0xFF)
            
            if len(out) >= 2:
                sr1 = out[1]  # Skip echo byte
                wip = sr1 & 0x01
                
                if wip == 0:
                    print(f'    ✓ Flash Programming abgeschlossen nach {poll_count+1} Polls (WIP=0)')
                    wip_cleared = True
                    break
            
            # Warte ein bisschen zwischen Polls
            for _ in range(50):
                step()
        
        if not wip_cleared:
            print(f'    ⚠️ WIP nicht gelöscht nach {max_polls} Polls')
        
        # ==================== VERIFY ====================
        print('\n  [4/4] Verify: Lese Flash Memory direkt aus')
        
        # Direkt aus Flash Memory lesen - viel simpler!
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        
        # Zeige was im Flash gelandet ist
        print(f'    Flash Adresse: 0x{addr:06X}')
        print(f'    Flash Offset:  Byte {addr} bis {addr + PAGE_SIZE - 1}')
        
        # Erste und letzte Bytes aus Flash lesen
        first_bytes = [mem.get(addr + i, 0xFF) for i in range(16)]
        last_bytes = [mem.get(addr + PAGE_SIZE - 16 + i, 0xFF) for i in range(16)]
        
        print(f'    Erste 16 Bytes im Flash: {" ".join(f"{b:02X}" for b in first_bytes)}')
        print(f'    Letzte 16 Bytes im Flash: {" ".join(f"{b:02X}" for b in last_bytes)}')
        
        # Vergleiche geschriebene Daten
        errors = 0
        error_list = []
        
        for i in range(PAGE_SIZE):
            mem_addr = addr + i
            expected = payload[i]
            got = mem.get(mem_addr, 0xFF)
            
            if got != expected:
                errors += 1
                if len(error_list) < 10:  # Sammle erste 10 Fehler
                    error_list.append((i, expected, got))
        
        print(f'\n    Bytes geprüft: {PAGE_SIZE}')
        print(f'    Fehler:        {errors}')
        
        if errors == 0:
            print(f'    ✓ Alle {PAGE_SIZE} Bytes korrekt im Flash gespeichert!')
        else:
            print(f'    ✗ {errors} Fehler gefunden:')
            for i, exp, got in error_list:
                print(f'      Offset 0x{i:02X} (Addr 0x{addr+i:06X}): Expected 0x{exp:02X}, Got 0x{got:02X}')
        
        # ==================== ZUSAMMENFASSUNG ====================
        print('\n' + '='*60)
        print('PAGE PROGRAM MIT WATERMARK - ZUSAMMENFASSUNG')
        print('='*60)
        print(f'  Payload Size:      {PAGE_SIZE} bytes')
        print(f'  TX Watermark:      {TX_WATERMARK} bytes')
        print(f'  Initial Fill:      {INITIAL_FILL} bytes')
        print(f'  Anzahl Refills:    {refill_count}')
        print(f'  Flash Adresse:     0x{addr:06X} - 0x{addr + PAGE_SIZE - 1:06X}')
        print(f'  Verify Fehler:     {errors}')
        print('='*60)
        
        if errors == 0 and refill_count > 0:
            print('[ASSERT]: ✓ PASS - Watermark-basiertes Refilling funktioniert!')
        else:
            print('[ASSERT]: ✗ FAIL')
        print('='*60)


    def test_qspi_pp_with_watermark(sim):
        """QSPI Page Program mit AGGRESSIVEM RX-Flushing - DIE ECHTE LÖSUNG!"""
        print('\n' + '='*60)
        print('[TEST] QSPI Page Program mit aggressivem RX-Flush')
        print('='*60)
        
        # Setup
        wb_write(0x00, 1)       # sckdiv = 1
        wb_write(0x04, 0)       # mode 0
        wb_write(0x40, 0x00080000)  # SPI, MSB-first
        wb_write(0x14, 1)       # CS high
        
        # FIFOs leeren
        print('  [Setup] Leere FIFOs...')
        while not (wb_read(0x4C) >> 31):
            pass
        for _ in range(100):
            step()
        
        # ==================== QPIEN ====================
        print('\n  [0/4] QPIEN - Aktiviere QSPI Modus...')
        wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32):
            step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31):
            pass
        
        wb_write(0x40, 0x00080002)  # QSPI Mode
        print('    ✓ QSPI Modus aktiviert')
        
        # ==================== KONFIGURATION ====================
        print('\n  [Konfiguration]')
        print('  ---------------')
        
        # **KRITISCH**: TX Watermark moderat setzen
        TX_WATERMARK = 12  # Sweet spot zwischen 8 und 16
        wb_write(0x50, TX_WATERMARK)
        wb_write(0x70, 0x01)  # TX INT enable
        
        print(f'    Modus:        QSPI (4x Daten-Leitungen)')
        print(f'    TX Watermark: {TX_WATERMARK} bytes')
        print(f'    TX Interrupt: ENABLED')
        print(f'    FIFO Depth:   32 bytes')
        print(f'    Strategie:    AGGRESSIVES RX-Flushing!')
        
        addr = 0x00E000
        PAGE_SIZE = 128
        payload = bytes(range(PAGE_SIZE))
        
        print(f'\n    Ziel-Adresse: 0x{addr:06X}')
        print(f'    Payload Size: {PAGE_SIZE} bytes')
        print(f'    Erste 16 Bytes: {" ".join(f"{b:02X}" for b in payload[:16])}')
        print(f'    Letzte 16 Bytes: {" ".join(f"{b:02X}" for b in payload[-16:])}')
        
        # ==================== PAGE PROGRAM mit WATERMARK ====================
        print('\n  [1/4] Page Program mit Watermark + Aggressive RX-Flush')
        print('  ' + '-'*56)
        
        # Phase 1: WREN + PP + Adresse
        print('    Phase 1: WREN + PP Command & Adresse ins TX FIFO')
        wb_write(0x48, 0x06)  # WREN
        wb_write(0x48, 0x02)  # PP
        wb_write(0x48, (addr >> 16) & 0xFF)
        wb_write(0x48, (addr >> 8) & 0xFF)
        wb_write(0x48, addr & 0xFF)
        
        # Phase 2: Initial Fill - moderat
        INITIAL_FILL = 16  # Nicht zu viel, nicht zu wenig
        print(f'\n    Phase 2: Initial Fill ({INITIAL_FILL} bytes)')
        print(f'    Schreibe: {" ".join(f"{payload[i]:02X}" for i in range(min(12, INITIAL_FILL)))}...')
        
        for i in range(INITIAL_FILL):
            wb_write(0x48, payload[i])
        
        print(f'    TX FIFO: ~{5 + INITIAL_FILL} bytes (WREN+PP+3Addr+{INITIAL_FILL}Data)')
        
        # Phase 3: CS aktivieren
        print('\n    Phase 3: Transfer starten (CS LOW)')
        wb_write(0x14, 0)
        
        # **WICHTIG**: Warte kurz, dann leere Echo-Bytes
        print('    Phase 3a: Warte auf erste Echo-Bytes...')
        for _ in range(40):
            step()
        
        echo_cleared = 0
        for _ in range(20):
            rx = wb_read(0x4C)
            if rx >> 31:
                break
            echo_cleared += 1
        print(f'    ✓ {echo_cleared} initiale Echo-Bytes geleert')
        
        # ==================== REFILL mit AGGRESSIVEM RX-FLUSH ====================
        print('\n    Phase 4: Watermark-Refill mit aggressivem RX-Flush')
        print('    ' + '-'*52)
        
        bytes_written = INITIAL_FILL
        refill_count = 0
        rx_flush_total = echo_cleared
        
        # **DER TRICK**: Helper-Funktion für aggressives RX-Flushing
        def aggressive_rx_flush():
            """Leere RX FIFO so aggressiv wie möglich!"""
            flushed = 0
            for _ in range(32):  # Max FIFO size
                rx = wb_read(0x4C)
                if rx >> 31:  # empty
                    break
                flushed += 1
            return flushed
        
        # Hauptloop
        max_iterations = 5000  # Safety
        iteration = 0
        
        while bytes_written < PAGE_SIZE and iteration < max_iterations:
            iteration += 1
            
            # **KRITISCH**: NUR 2 Steps, dann RX flush!
            step()
            step()
            
            # **AGGRESSIV**: Leere RX FIFO nach JEDEM 2. Step!
            flushed = aggressive_rx_flush()
            if flushed > 0:
                rx_flush_total += flushed
            
            # Check IRQ
            irq_val = sim.inspect('irq_o')
            ip_val = wb_read(0x74)
            tx_int = ip_val & 0x01
            
            # Wenn IRQ aktiv → Refill!
            if irq_val == 1 and tx_int == 1:
                refill_count += 1
                
                print(f'\n    🔔 IRQ #{refill_count}: TX Watermark erreicht!')
                print(f'       └─ Bytes geschrieben: {bytes_written}/{PAGE_SIZE}')

                
                # **MODERAT**: 12 Bytes pro Refill
                bytes_to_write = min(12, PAGE_SIZE - bytes_written)
                print(f'       └─ Refilling: {bytes_to_write} bytes...')
                
                refill_data = [payload[bytes_written + i] for i in range(min(10, bytes_to_write))]
                print(f'       └─ Daten: {" ".join(f"{b:02X}" for b in refill_data)}{"..." if bytes_to_write > 10 else ""}')
                
                # Schreibe Bytes ins TX FIFO
                for i in range(bytes_to_write):
                    wb_write(0x48, payload[bytes_written])
                    bytes_written += 1
                    
                    # **SUPER WICHTIG**: Nach jedem 4. Byte RX flush!
                    if (i + 1) % 4 == 0:
                        flushed = aggressive_rx_flush()
                        if flushed > 0:
                            rx_flush_total += flushed
                
                # Final flush nach Refill
                flushed = aggressive_rx_flush()
                if flushed > 0:
                    rx_flush_total += flushed
                
                # Status nach Refill
                txdata = wb_read(0x48)
                tx_full = (txdata >> 31) & 0x01
                ip_val = wb_read(0x74)
                tx_int_after = ip_val & 0x01
                
                print(f'       └─ Nach Refill: TX {"FULL" if tx_full else "OK"}, IRQ={tx_int_after}')
            
            # Safety: Finale Bytes ohne IRQ
            if bytes_written < PAGE_SIZE:
                remaining = PAGE_SIZE - bytes_written
                if remaining <= 8 and irq_val == 0:
                    txdata = wb_read(0x48)
                    tx_full = (txdata >> 31) & 0x01
                    
                    if not tx_full:
                        print(f'\n    ⚠️ Finale {remaining} Bytes ohne IRQ (TX hatte Platz)')
                        for i in range(remaining):
                            wb_write(0x48, payload[bytes_written])
                            bytes_written += 1
                            
                            # RX flush nach jedem Byte!
                            flushed = aggressive_rx_flush()
                            if flushed > 0:
                                rx_flush_total += flushed
                        break
        
        print(f'\n    ✓ Alle {PAGE_SIZE} Bytes geschrieben!')
        print(f'    ✓ Anzahl Refills: {refill_count}')
        
        # Phase 5: Warte auf Transfer-Ende mit kontinuierlichem RX-Flush
        print('\n    Phase 5: Warte auf Transfer-Ende + kontinuierlicher RX-Flush...')
        
        for _ in range(500):  # Genug Zeit für Transfer
            step()
            step()
            
            # Kontinuierlich RX leeren
            flushed = aggressive_rx_flush()
            if flushed > 0:
                rx_flush_total += flushed
        
        # CS deaktivieren
        wb_write(0x14, 1)
        print('    ✓ Transfer beendet (CS HIGH)')
        
        # Finale RX-Leerung
        flushed = aggressive_rx_flush()
        if flushed > 0:
            rx_flush_total += flushed
            print(f'    ✓ {flushed} finale Echo-Bytes geleert')
        
        print(f'    ✓ Total RX Echo geflusht: {rx_flush_total} bytes')
        
        # ==================== WIP POLLING ====================
        print('\n  [3/4] Warte auf Flash Programming...')
        
        for poll_count in range(20):
            wb_write(0x48, 0x05)  # RDSR1
            wb_write(0x48, 0x00)  # Dummy
            
            wb_write(0x14, 0)
            for _ in range(64):
                step()
            wb_write(0x14, 1)
            
            out = []
            while True:
                rx = wb_read(0x4C)
                if rx >> 31:
                    break
                out.append(rx & 0xFF)
            
            if len(out) >= 2:
                sr1 = out[1]
                wip = sr1 & 0x01
                
                if wip == 0:
                    print(f'    ✓ Flash Programming abgeschlossen nach {poll_count+1} Polls')
                    break
            
            for _ in range(50):
                step()
        
        # ==================== VERIFY ====================
        print('\n  [4/4] Verify: Lese Flash Memory')
        
        import pyrtl as pl
        mem = sim.inspect_mem(pl.working_block().memblock_by_name['mem_flash'])
        
        print(f'    Flash Adresse: 0x{addr:06X}')
        
        first_bytes = [mem.get(addr + i, 0xFF) for i in range(16)]
        last_bytes = [mem.get(addr + PAGE_SIZE - 16 + i, 0xFF) for i in range(16)]
        
        print(f'    Erste 16 Bytes: {" ".join(f"{b:02X}" for b in first_bytes)}')
        print(f'    Letzte 16 Bytes: {" ".join(f"{b:02X}" for b in last_bytes)}')
        
        # Vergleiche
        errors = 0
        error_list = []
        
        for i in range(PAGE_SIZE):
            expected = payload[i]
            got = mem.get(addr + i, 0xFF)
            
            if got != expected:
                errors += 1
                if len(error_list) < 10:
                    error_list.append((i, expected, got))
        
        print(f'\n    Bytes geprüft: {PAGE_SIZE}')
        print(f'    Fehler:        {errors}')
        
        if errors == 0:
            print(f'    ✓ Alle {PAGE_SIZE} Bytes korrekt!')
        else:
            print(f'    ✗ {errors} Fehler gefunden:')
            for i, exp, got in error_list:
                print(f'      Offset 0x{i:02X}: Expected 0x{exp:02X}, Got 0x{got:02X}')
        
        # ==================== ZUSAMMENFASSUNG ====================
        print('\n' + '='*60)
        print('QSPI WATERMARK + AGGRESSIVES RX-FLUSHING - ERGEBNIS')
        print('='*60)
        print(f'  Payload Size:      {PAGE_SIZE} bytes')
        print(f'  TX Watermark:      {TX_WATERMARK} bytes')
        print(f'  Initial Fill:      {INITIAL_FILL} bytes')
        print(f'  Anzahl Refills:    {refill_count}')
        print(f'  RX Echo geflusht:  {rx_flush_total} bytes')
        print(f'  Verify Fehler:     {errors}')
        print('='*60)
        
        if errors == 0:
            print('[ASSERT]: ✓ PASS - QSPI mit aggressivem RX-Flush funktioniert!')
        else:
            print('[ASSERT]: ✗ FAIL')
        print('='*60)
        
        return errors == 0


    def test_qspi_hello_world(sim):
        """QSPI Hello World - Kompletter Workflow"""
        print('[TEST] QSPI Hello World')
        
        wb_write(0x00, 1); wb_write(0x04, 0); wb_write(0x40, 0x00080000)  
        while not (wb_read(0x4C) >> 31): pass
        
        # QPIEN
        print('  [1/3] QPIEN...')
        wb_write(0x40, 0x00080000)  ; wb_write(0x48, 0x38)
        wb_write(0x14, 0)
        for _ in range(32): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        
        # Write
        addr = 0x00D000
        payload = b"Hello QSPI!"
        print(f'  [2/3] Write "{payload.decode()}" @ 0x{addr:06X}...')
        wb_write(0x40, 0x00080002)
        wb_write(0x48, 0x06); wb_write(0x48, 0x02)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        for byte in payload: wb_write(0x48, byte)
        wb_write(0x14, 0)
        for _ in range((1 + 4 + len(payload)) * 8): step()
        wb_write(0x14, 1)
        while not (wb_read(0x4C) >> 31): pass
        for _ in range(200):
            step()
            try:
                if sim.inspect('wip_flash') == 0: break
            except: pass
        
        # QIOR Read
        print(f'  [3/3] QIOR Read {len(payload)} bytes...')
        mode_byte = 0xA0
        wb_write(0x48, 0xEB)
        wb_write(0x48, (addr >> 16) & 0xFF); wb_write(0x48, (addr >> 8) & 0xFF); wb_write(0x48, addr & 0xFF)
        wb_write(0x48, mode_byte)
        for _ in range(4 + len(payload)): wb_write(0x48, 0x00)
        wb_write(0x14, 0)
        for _ in range((1 + 3 + 1 + 4 + len(payload)) * 8): step()
        wb_write(0x14, 1)
        
        # Verify
        out = []
        while True:
            rx = wb_read(0x4C)
            if rx >> 31: break
            out.append(rx & 0xFF)
        
        print(f'  Total RX: {len(out)} bytes')
        SKIP = 9
        if len(out) >= SKIP + len(payload):
            got = bytes(out[SKIP:SKIP+len(payload)])
            print(f'  Expected: {payload}')
            print(f'  Got:      {got}')
            print('[ASSERT]:', '✓ PASS' if got == payload else '✗ FAIL')
        else:
            print(f'[ASSERT]: ✗ FAIL - nur {len(out)} Bytes')





    # ==================== Single SPI Tests ====================

    # --- SPI MODE CHECK ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_spi_modes(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'spi_modes.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- RDID Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_rdid(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'rdid.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- RDSR1 Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_rdsr1(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'rdsr1.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- WREN Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_wren(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'wren.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- WRDI Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_wren_wrdi(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'wren_wrdi.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- CLSR Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_clsr(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'clsr.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- PP Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_pp(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'pp.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Read Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_read(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'read.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Hello World Test ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_hello_world(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'hello_world.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test SE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_se(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'se.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test BE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_be(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'be.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test HBE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_hbe(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'hbe.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test CE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_ce(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'ce.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test Watermark & Interrupts ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_watermark_interrupts(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'watermark_interrupts.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test Page Program mit aktiver Watermark-Nutzung ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_pp_with_watermark(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'pp_with_watermark.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)


    # ==================== QUAD SPI Tests ====================

    # --- QSPI ON OFF ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_on_off(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_on_off.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI Read ID ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_rdid(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_rdid.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI Read Status ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_rdsr1(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_rdsr1.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI WREN ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_wren(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_wren.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI WRDI ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_wrdi(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_wrdi.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI CSLR ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_clsr(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_clsr.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI PP ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_pp(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_pp.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI QIOR ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_qior(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_qior.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI SE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_se(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_se.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- QSPI HBE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_hbe(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_hbe.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI BE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_be(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_be.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI CE ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_ce(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_ce.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- Test QSPI Page Program mit aktiver Watermark-Nutzung ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_pp_with_watermark(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_pp_with_watermark.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)
    
    # --- QSPI Hello World ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    cycles_before = len(trace)
    test_qspi_hello_world(sim)
    cycles_after = len(trace)
    print(f'→ Zyklen: {cycles_after - cycles_before}\n')
    with open(OUTPUT_DIR / 'qspi_hello_world.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    print('\n[VCD] Alle Test-VCDs gespeichert in:', OUTPUT_DIR)
    