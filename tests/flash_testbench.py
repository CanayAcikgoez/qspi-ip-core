import pyrtl as pl
import sys
from pathlib import Path
project_root = Path(__file__).parent.parent # Fügt Projekt-Root zum Python-Path hinzu
sys.path.insert(0, str(project_root))



from src.flash import s25fl256l

sll = pl.shift_left_logical
srl = pl.shift_right_logical

# ---- Kommandos (nur die relevanten hier) ----
RDID    = 0x9F
RDSR1   = 0x05
WRDI    = 0x04
WREN    = 0x06
WRAR    = 0x71
QPIEN   = 0x38
QPIEX   = 0xF5
CLSR    = 0x30
PP      = 0x02
READ    = 0x03
SE      = 0x20
HBE     = 0x52
BE      = 0xD8
CE      = 0x60
QIOR    = 0xEB




if __name__ == "__main__":

    def send_bits(sim, bits, length=8): 
        if sim.inspect('qpi_0') == 1:
            for i in range(0,length,4): 
                nibble = (bits >> ((length-4)-i)) & 0xF
                #print(nibble)
                sim.step({'sclk': 0, 'cs': 0, 'i': nibble}) 
                sim.step({'sclk': 1, 'cs': 0, 'i': nibble}) 
        else:
            for i in range(length):
                sim.step({'sclk': 0, 'cs': 0, 'i': (bits >> ((length-1)-i)) & 1})
                sim.step({'sclk': 1, 'cs': 0, 'i': (bits >> ((length-1)-i)) & 1})          

    def read_bits(sim, length=8): 
        result = 0
        if sim.inspect('qpi_0') == 1:
            for i in range(0,length,4):
                #print(i)
                sim.step({'sclk': 1, 'cs': 0, 'i':0})
                sim.step({'sclk': 0, 'cs': 0, 'i':0})   # fallende Flanke
                o = sim.inspect('o') 
                #print(f'{i}: o:={o:02x}')
                result = (result << 4) | o
        else:
            for i in range(length):   
                sim.step({'sclk': 1, 'cs': 0, 'i':0})
                sim.step({'sclk': 0, 'cs': 0, 'i':0}) 
                o = sim.inspect('o')
                result = (result << 1) | o
        return result
    
    def test_qior(sim, addr, length, mode):
        # The QPI bit of Configuration Register 2 must be set (CR2V[1] = 1.
        # The number of dummy cycles is determined by the frequency of SCK. 
        # The latency is configured in CR3V[3:0].
        # The address can start at any byte location of the memory array. 
        # The address is automatically incremented after read.
        # Address jumps can be done without the need for additional Quad I/O Read instructions. 
        # This is controlled through the setting of the Mode bits 7-4. 
        # If the Mode bits equal Axh, then the device remains in Quad I/O High Performance Read Mode 
        # and the next address can be entered (after CS# is raised high and then asserted low) 
        # without requiring the EBh or ECh instruction. Otherwise then the next time CS# is raised high 
        # the device will be released from Quad I/O High Performance Read mode.


        print(f"Test QIOR  ({QIOR:02X}h) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, QIOR)  
        send_bits(sim, addr, length=24)  
        send_bits(sim, mode) # mode = QIOR
        # dummys werden in der FSM abhängig von den CR3V[3:0] Einstellungen erzeugt
        #while (sim.inspect('state_0') != 3):
        #    print(sim.inspect('state_0'))
        for i in range(4): # Dummy/2 Zyklen
            read_bits(sim)
        data = {}
        for _ in range(length):
            d = read_bits(sim)
            data[f'{addr}'] = d
            print(f"0x{addr:06X}: {chr(d)} ({d:02X})")
            addr = addr + 1
        sim.step({'cs':1, 'sclk':0, 'i':0})
        return data

    def test_rdid(sim):
        print(f"Test RDID  ({RDID:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, RDID)  
        print(f"Manufacturer: 0x{read_bits(sim):02X}")
        print(f"Type        : 0x{read_bits(sim):02X}")
        print(f"Size        : 0x{read_bits(sim):02X}")
        sim.step({'cs':1, 'sclk':0, 'i':0})

    def test_rdsr1(sim):
        print(f"Test RDSR1 ({RDSR1:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, RDSR1)  
        data = read_bits(sim)
        print(f"SR1V: 0x{data:02X}")
        sim.step({'cs':1, 'sclk':0, 'i':0})
        return data

    def test_wren(sim):
        print(f"Test WREN  ({WREN:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, WREN) 
        sim.step({'cs':1, 'sclk':0, 'i':0})    

    def test_wrdi(sim):
        print(f"Test WRDI  ({WRDI:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, WRDI)  
        sim.step({'cs':1, 'sclk':0, 'i':0})  

    def test_qpien(sim):
        print(f"Test QPIEN ({QPIEN:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, QPIEN)  
        sim.step({'cs':1, 'sclk':0, 'i':0})  

    def test_qpiex(sim):
        print(f"Test QPIEX ({QPIEX:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, QPIEX) 
        sim.step({'cs':1, 'sclk':0, 'i':0})   

    def test_clsr(sim):
        print(f"Test CLSR  ({CLSR:02X}h)")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, CLSR)  
        sim.step({'cs':1, 'sclk':0, 'i':0})     

    def test_pp(sim, addr, data):
        print(f"Test Page Program ({PP:02X}h) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, PP)  
        send_bits(sim, addr, length=24)  
        for byte in data:
            #print(f'{byte:0x}')
            send_bits(sim,byte)
        sim.step({'cs':1, 'sclk':0, 'i':0})               

    def test_read(sim, addr, length):
        print(f"Test READ  ({READ:02X}h) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, READ)  
        send_bits(sim, addr, length=24)  
        data = {}
        for _ in range(length):
            d = read_bits(sim)
            data[f'{addr}'] = d
            print(f"0x{addr:06X}: {chr(d)}")
            addr = addr + 1
        sim.step({'cs':1, 'sclk':0, 'i':0})
        return data
    
    def patch_mem(sim,addr,length):
        memdict = sim.memvalue 
        for addr in range(addr, addr+length):
            memdict[0][addr] = 0xFF  
        sim.memvalue = memdict  

    def test_se(sim, addr):
        print(f"Test Sector Erase ({SE:02X}h) (4KB) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, SE)  
        send_bits(sim, addr, length=24)  
        sim.step({'cs':1, 'sclk':0, 'i':0})
        patch_mem(sim, addr,length=2**12)
        
    def test_hbe(sim, addr):
        print(f"Test Half Block Erase ({HBE:02X}h) (32KB) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, HBE)  
        send_bits(sim, addr, length=24)  
        sim.step({'cs':1, 'sclk':0, 'i':0})
        patch_mem(sim, addr, length=2**15)

    def test_be(sim, addr):
        print(f"Test Block Erase ({BE:02X}h) (64KB) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, BE)  
        send_bits(sim, addr, length=24)  
        sim.step({'cs':1, 'sclk':0, 'i':0})
        patch_mem(sim, addr, length=2**16)

    def test_ce(sim, addr):
        print(f"Test Chip Erase ({CE:02X}h) (32MB) from 0x{addr:06X}")
        sim.step({'cs':0, 'sclk':0, 'i':0})
        send_bits(sim, CE)  
        send_bits(sim, addr, length=24)  
        sim.step({'cs':1, 'sclk':0, 'i':0})
        patch_mem(sim, addr, length=2**24)

    def print_mem(sim, block, addr, data, end=' '):
        mem = sim.inspect_mem(block.memblock_by_name['mem_0'])
        for a in range(addr,addr+len(data)):
            print(f'{a:06X}:{(mem[a]):02X}',end=end) 
        print()       

    # === Simulation starten ===

    block = pl.working_block()

    AW = 16  # 64KB Speicher

    cs, sclk, i = pl.input_list('cs sclk i/4') 
    o           = pl.Output(4,'o')

    o <<= s25fl256l(cs, sclk, i)

    flash_default_values= {block.memblock_by_name['mem_0'] : {addr: 0xFF for addr in range(2**AW)}}

    trace = pl.SimulationTrace()
    sim = pl.Simulation(tracer=trace, memory_value_map=flash_default_values)

    sim.step({'cs':1, 'sclk':0, 'i':0})

    # Output-Ordner definieren
    OUTPUT_DIR = Path(__file__).parent.parent / "artifacts" / "flash_testbench"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # --- Test 1: RDID ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdid(sim)
    with open(OUTPUT_DIR / 'test_01_rdid.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 2: WREN ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_02_wren.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 3: RDSR1 ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdsr1(sim)
    with open(OUTPUT_DIR / 'test_03_rdsr1.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 4: QPIEN ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_qpien(sim)
    with open(OUTPUT_DIR / 'test_04_qpien.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 5: QPIEX ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_qpiex(sim)
    with open(OUTPUT_DIR / 'test_05_qpiex.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 6: WRDI ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wrdi(sim)
    with open(OUTPUT_DIR / 'test_06_wrdi.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 7: CLSR ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_clsr(sim)
    with open(OUTPUT_DIR / 'test_07_clsr.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 8: WREN (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_08_wren_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 9: Page Program "Hello World!" ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    addr = 0x000000
    data = b"Hello World!"
    test_pp(sim, addr, data)
    print_mem(sim, block, addr, data)
    wip = test_rdsr1(sim) & 0x1
    while (wip):
        wip = test_rdsr1(sim) & 0x1
    with open(OUTPUT_DIR / 'test_09_pp_hello.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 10: READ ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_read(sim, addr, len(data))
    with open(OUTPUT_DIR / 'test_10_read.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 11: WREN (3) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_11_wren_3.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 12: Page Program Reversed ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    addr = 0x000000
    data = b"Hello World!"[::-1]
    test_pp(sim, addr, data)
    with open(OUTPUT_DIR / 'test_12_pp_reversed.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 13: Sector Erase ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_se(sim, 0x04)
    print_mem(sim, block, addr, data)
    wip = test_rdsr1(sim) & 0x1
    while (wip):
        wip = test_rdsr1(sim) & 0x1
    with open(OUTPUT_DIR / 'test_13_sector_erase.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 14: RDID (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdid(sim)
    with open(OUTPUT_DIR / 'test_14_rdid_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 15: QPIEN (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_qpien(sim)
    with open(OUTPUT_DIR / 'test_15_qpien_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 16: RDID in QPI ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdid(sim)
    with open(OUTPUT_DIR / 'test_16_rdid_qpi.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 17: WREN (4) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_17_wren_4.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 18: RDSR1 (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdsr1(sim)
    with open(OUTPUT_DIR / 'test_18_rdsr1_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 19: WRDI (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wrdi(sim)
    with open(OUTPUT_DIR / 'test_19_wrdi_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 20: RDSR1 (3) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdsr1(sim)
    with open(OUTPUT_DIR / 'test_20_rdsr1_3.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 21: WREN (5) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_21_wren_5.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 22: RDSR1 (4) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdsr1(sim)
    with open(OUTPUT_DIR / 'test_22_rdsr1_4.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 23: CLSR (2) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_clsr(sim)
    with open(OUTPUT_DIR / 'test_23_clsr_2.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 24: RDSR1 (5) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_rdsr1(sim)
    with open(OUTPUT_DIR / 'test_24_rdsr1_5.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 25: WREN (6) ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_wren(sim)
    with open(OUTPUT_DIR / 'test_25_wren_6.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 26: Page Program at 0x00033 ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    addr = 0x00033
    data = b"Hello World!"
    test_pp(sim, addr, data)
    print_mem(sim, block, addr, data)
    wip = test_rdsr1(sim) & 0x1
    while (wip):
        wip = test_rdsr1(sim) & 0x1
    with open(OUTPUT_DIR / 'test_26_pp_0x00033.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    # --- Test 27: QIOR Read ---
    trace = pl.SimulationTrace(); sim.tracer = trace
    test_qior(sim, addr, len(data), mode=0xA0)
    with open(OUTPUT_DIR / 'test_27_qior.vcd', 'w', encoding='utf-8') as f: trace.print_vcd(f)

    print(f'\n[VCD] Alle {27} Test-VCDs gespeichert in {OUTPUT_DIR}')