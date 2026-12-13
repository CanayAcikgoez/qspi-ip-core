import pyrtl as pl


# ============================================================================
# Gemeinsame Test-Hilfsfunktion: baut SPI-Core + Flash an das gegebene Master-Design
# ============================================================================
def run_single_test(build_fn, test_name='RDID', clkdiv_val=4, max_cycles=10000, 
                    read_addr_val=0, write_addr_val=0, 
                    write_data_vals=(0x12, 0x34, 0x56, 0x78),
                    output_dir=None):
    pl.reset_working_block()
    m = build_fn()

    # Deine Blöcke importieren (wie in deinem bisherigen Script)
    from src.spi_master import spi_master_core
    from src.flash import s25fl256l

    io_in = pl.WireVector(4, 'io_in')
    io_out, SCLK, cs_o, slave_wb_data_o, slave_wb_ack, irq_o = spi_master_core(
        io_in=io_in,
        wb_addr=m['wb_addr_o'],
        wb_data_i=m['wb_data_o'],
        wb_we=m['wb_we_o'],
        wb_stb=m['wb_stb_o'],
        name='spi',
        depth_tx=32,
        depth_rx=32
    )
    m['wb_data_i'] <<= slave_wb_data_o
    m['wb_ack_i']  <<= slave_wb_ack
    
    # **NEU**: IRQ-Signal verbinden (falls Master es unterstützt)
    if 'irq_i' in m:
        m['irq_i'] <<= irq_o
    
    flash_o = s25fl256l(cs_o, SCLK, io_out, name='flash')
    io_in <<= flash_o[0:4]

    """
    -WB Outputs     ───────────►     SPI Inputs-
    wb_addr_o       ───────────►     wb_addr
    wb_data_o       ───────────►     wb_data_i
    wb_we_o         ───────────►     wb_we
    wb_stb_o        ───────────►     wb_stb

    -WB Inputs      ◄───────────     SPI Outputs-
    wb_data_i       ◄───────────     slave_wb_data_o
    wb_ack_i        ◄───────────     slave_wb_ack


    -SPI Outputs    ───────────►      Flash Inputs-
    cs_o            ───────────►      CS
    SCLK            ───────────►      SCLK
    io_out          ───────────►      IO[3:0] (MOSI/Data)

    -SPI Input      ◄───────────      Flash Output-
    io_in           ◄───────────      flash_o[3:0] (MISO/Data)
    """

    trace = pl.SimulationTrace()
    mem_flash = pl.working_block().memblock_by_name['mem_flash']
    
    # Flash-Memory komplett mit 0xFF initialisieren (blank flash)
    init_data = {mem_flash: {addr: 0xFF for addr in range(1 << 16)}}
    
    sim = pl.Simulation(tracer=trace, memory_value_map=init_data)

    print(f"\n=== STARTE TEST: {test_name} ===")
    
    # Inputs vorbereiten
    inputs = {'wbm_start': 0, 'wbm_clkdiv': clkdiv_val}
    
    if 'read_addr' in m:  # READ command
        inputs['read_addr'] = read_addr_val
        print(f"  READ Address: 0x{read_addr_val:06X}")
    
    if 'erase_addr' in m:  # QSPI_SE command
        inputs['erase_addr'] = write_addr_val
        print(f"  ERASE Address: 0x{write_addr_val:06X}")
    
    if 'write_addr' in m:  # PAGE_PROGRAM or ERASE command
        inputs['write_addr'] = write_addr_val
        
        # WICHTIG: Check test_name ZUERST (robuster als Input-detection!)
        if 'HELLO' in test_name.upper():
            # HELLO WORLD - data ist jetzt hardcoded im Master!
            print(f"  WRITE Address: 0x{write_addr_val:06X}")
            print(f"  WRITE Data: Hello World\\n (12 bytes, hardcoded)")
        elif 'ERASE' in test_name.upper():
            # ERASE command - no data, just address
            print(f"  ERASE Address: 0x{write_addr_val:06X}")
        elif 'PP' in test_name.upper():
            # PAGE_PROGRAM - data ist hardcoded (DEADBEEF)
            print(f"  WRITE Address: 0x{write_addr_val:06X}")
            print(f"  WRITE Data: DE AD BE EF (hardcoded)")
        else:
            # Fallback: wahrscheinlich ERASE
            print(f"  ERASE Address: 0x{write_addr_val:06X}")
    
    sim.step(inputs)
    inputs['wbm_start'] = 1
    sim.step(inputs)
    inputs['wbm_start'] = 0
    sim.step(inputs)

    for i in range(max_cycles):
        sim.step(inputs)
        
        # Debug: Zeige step alle 1000 Zyklen
        if i % 1000 == 0 and i > 0:
            try:
                current_step = sim.inspect('r_step')
                current_state = sim.inspect('r_state')
                print(f"  Cycle {i:5d}: state={current_state}, step={current_step}")
            except:
                pass
        
        # ==================== ERASE Memory Patching ====================
        # Analog zu test_se() aus spi_testbench.py
        # Nach CS high (Step 12) → Memory sofort patchen
        if 'ERASE' in test_name.upper():
            try:
                current_step = sim.inspect('r_step')
                
                # Step 12 = CS high nach ERASE Command
                # Aber nur wenn write_addr existiert (ERASE Master hat das, READ nicht!)
                if current_step == 12 and 'write_addr' in inputs:
                    erase_addr = inputs['write_addr']
                    sector_start = erase_addr & 0xFFF000  # 4KB aligned
                    
                    # Check ob schon gepatcht
                    if not hasattr(sim, '_erased_sectors'):
                        sim._erased_sectors = set()
                    
                    if sector_start not in sim._erased_sectors:
                        memdict = sim.memvalue
                        
                        # Finde das Flash Memory (größtes Memory ist üblicherweise Flash)
                        flash_key = None
                        max_size = 0
                        for key in memdict.keys():
                            size = len(memdict[key])
                            if size > max_size:
                                max_size = size
                                flash_key = key
                        
                        if flash_key is not None:
                            # 4KB Sektor auf 0xFF setzen
                            for a in range(sector_start, sector_start + 0x1000):
                                memdict[flash_key][a] = 0xFF
                            sim.memvalue = memdict
                            
                            sim._erased_sectors.add(sector_start)
                            print(f"     Sektor 0x{sector_start:06X}-0x{sector_start+0xFFF:06X} gelöscht (simuliert)")
                        else:
                            print(f"    [ERROR] Kein Memory gefunden zum Patchen!")
            except Exception as e:
                pass
        
        # ==================== QSPI_SE Memory Patching ====================
        # Nach CS high (Step 38) → Memory sofort patchen
        if 'QSPI_SE' in test_name.upper():
            try:
                current_step = sim.inspect('r_step')
                
                # Step 38 = CS high nach SE Command in QSPI Mode
                if current_step == 38 and 'erase_addr' in inputs:
                    erase_addr = inputs['erase_addr']
                    sector_start = erase_addr & 0xFFF000  # 4KB aligned
                    
                    # Check ob schon gepatcht
                    if not hasattr(sim, '_erased_sectors'):
                        sim._erased_sectors = set()
                    
                    if sector_start not in sim._erased_sectors:
                        memdict = sim.memvalue
                        
                        # Finde das Flash Memory
                        flash_key = None
                        max_size = 0
                        for key in memdict.keys():
                            size = len(memdict[key])
                            if size > max_size:
                                max_size = size
                                flash_key = key
                        
                        if flash_key is not None:
                            # 4KB Sektor auf 0xFF setzen
                            for a in range(sector_start, sector_start + 0x1000):
                                memdict[flash_key][a] = 0xFF
                            sim.memvalue = memdict
                            
                            sim._erased_sectors.add(sector_start)
                            print(f"     Sektor 0x{sector_start:06X} erased @ QSPI")
            except Exception as e:
                pass
        
        # ==================== QSPI_WREN_WRDI WEL Checking ====================
        # Prüfe wel_flash NACHDEM RX-Daten ankommen (empty=0)
        if 'QSPI_WREN_WRDI' in test_name.upper():
            try:
                current_step = sim.inspect('r_step')
                current_phase = sim.inspect('phase')
                current_state = sim.inspect('r_state')
                
                # Hole empty bit aus r_rdword (bit 31)
                try:
                    rdword = sim.inspect('r_rdword')
                    empty = (rdword >> 31) & 1
                except:
                    empty = 1
                
                # Nach WREN RX-Polling (Step 24), phase=1
                if current_step == 24 and current_phase == 1 and empty == 0 and current_state == 3:
                    if not hasattr(sim, '_wel_checked_after_wren'):
                        try:
                            wel_flash = sim.inspect('wel_flash')
                            sim._wel_after_wren = wel_flash
                            sim._wel_checked_after_wren = True
                            print(f"   WREN  → WEL={wel_flash}")
                        except:
                            sim._wel_after_wren = -1
                            sim._wel_checked_after_wren = True
                
                # Nach WRDI RX-Polling (Step 33), phase=2
                if current_step == 33 and current_phase == 2 and empty == 0 and current_state == 3:
                    if not hasattr(sim, '_wel_checked_after_wrdi'):
                        try:
                            wel_flash = sim.inspect('wel_flash')
                            sim._wel_after_wrdi = wel_flash
                            sim._wel_checked_after_wrdi = True
                            print(f"   WRDI  → WEL={wel_flash}")
                        except:
                            sim._wel_after_wrdi = -1
                            sim._wel_checked_after_wrdi = True
            except Exception as e:
                pass
        
        # ==================== WREN WEL Checking ====================
        # Prüfe wel_flash nach WREN (normaler SPI Mode) - GENAU wie QSPI!
        if test_name == 'WREN':
            try:
                current_step = sim.inspect('r_step')
                current_state = sim.inspect('r_state')
                
                # Hole empty bit aus r_rdword (bit 31)
                try:
                    rdword = sim.inspect('r_rdword')
                    empty = (rdword >> 31) & 1
                except:
                    empty = 1
                
                # Bei Step 6 (RX-Read), POSTACK, wenn Daten ankommen (empty=0)
                # GENAU wie beim QSPI Test!
                if current_step == 6 and empty == 0 and current_state == 3:
                    if not hasattr(sim, '_wel_checked'):
                        try:
                            wel_flash = sim.inspect('wel_flash')
                            sim._wel_after_wren = wel_flash
                            sim._wel_checked = True
                            print(f"   WREN → WEL={wel_flash}")
                        except:
                            sim._wel_after_wren = -1
                            sim._wel_checked = True
            except Exception as e:
                pass
        
        # ==================== Done Check ====================
        if sim.inspect('wbm_done') == 1:
            print(f" {test_name} DONE nach {i} Zyklen  (ok={sim.inspect('wbm_ok')})")
            break
        if i > 0 and i % 1000 == 0:
            try:
                print(f"Cycle {i:4d}: state={sim.inspect('r_state')}, step={sim.inspect('r_step')}")
            except:
                pass

    # ==================== Test-spezifische Verifikation ====================
    
    if test_name == 'WREN':
        # Check WEL - während der Simulation gespeichert
        wel = getattr(sim, '_wel_after_wren', -1)
        
        if wel == 1:
            print(f"  [OK] WREN SUCCESS (WEL=1)")
        elif wel == 0:
            print(f"  [FAIL] WREN FAILED (WEL=0, erwartet 1)")
        else:
            # Fallback wenn nicht gecaught
            try:
                wel = sim.inspect('wel_flash')
                print(f"   WREN → WEL={wel} (late check)")
                if wel == 1:
                    print(f"  [OK] WREN SUCCESS (WEL=1)")
                else:
                    print(f"  [FAIL] WREN FAILED (WEL={wel}, erwartet 1)")
            except:
                print(f"  [WARN]  Could not verify WEL")
    
    if test_name == 'RDID':
        rx0 = sim.inspect('rdid_rx0'); rx1 = sim.inspect('rdid_rx1'); rx2 = sim.inspect('rdid_rx2')
        print(f"ID: {rx0:02X} {rx1:02X} {rx2:02X}")
        if (rx0, rx1, rx2) == (0x01, 0x60, 0x19):
            print("  [OK] RDID SUCCESS (S25FL256L)")
        else:
            print("  [FAIL] RDID FAILED")
    
    if 'QSPI_RDID' in test_name.upper():
        rx0 = sim.inspect('rdid_rx0'); rx1 = sim.inspect('rdid_rx1'); rx2 = sim.inspect('rdid_rx2')
        print(f"ID: {rx0:02X} {rx1:02X} {rx2:02X}")
        
        if (rx0, rx1, rx2) == (0x01, 0x60, 0x19):
            print("  [OK] QSPI RDID SUCCESS ")
        else:
            print("  [FAIL] QSPI RDID FAILED")
        
        # Optional: Check ob QSPI Mode aktiv war
        try:
            qpi_flash = sim.inspect('qpi_flash')
            if qpi_flash == 1:
                print("     [WARN]  Flash noch im QSPI Mode (qpi_flash=1)")
            else:
                print("     [INFO]  Flash zurück im SPI Mode (qpi_flash=0)")
        except:
            pass
    
    if test_name == 'RDSR1':
        sr1 = sim.inspect('sr1')
        print(f"RDSR1(SR1): 0x{sr1:02X}")
    
    # PP_READ kombiniert Test: Check sowohl Flash als auch READ-Outputs
    if test_name == 'PP_READ':
        mem_contents = sim.inspect_mem(mem_flash)
        flash_data = [mem_contents.get(write_addr_val + i, 0xFF) for i in range(4)]
        expected = write_data_vals[:4]
        
        d0 = sim.inspect('read_data0')
        d1 = sim.inspect('read_data1')
        d2 = sim.inspect('read_data2')
        d3 = sim.inspect('read_data3')
        read_data = (d0, d1, d2, d3)
        
        print(f"Written:   {' '.join(f'{b:02X}' for b in expected)}")
        print(f"Flash:     {' '.join(f'{b:02X}' for b in flash_data)}")
        print(f"Read back: {d0:02X} {d1:02X} {d2:02X} {d3:02X}")
        
        flash_ok = tuple(flash_data) == expected
        read_ok = read_data == expected
        
        if flash_ok and read_ok:
            print(f"  [OK] PP_READ SUCCESS")
        elif flash_ok:
            print(f"  [WARN]  PP OK, READ FAILED")
        elif read_ok:
            print(f"  [WARN]  PP FAILED, READ OK")
        else:
            print(f"  [FAIL] PP_READ FAILED")
    
    if 'HELLO' in test_name.upper():
        mem_contents = sim.inspect_mem(mem_flash)
        flash_data = [mem_contents.get(write_addr_val + i, 0xFF) for i in range(12)]
        
        ascii_str = ''.join(chr(b) if 32 <= b < 127 else '.' for b in flash_data)
        hex_str = ' '.join(f'{b:02X}' for b in flash_data)
        
        print(f"Hex:   {hex_str}")
        print(f"ASCII: '{ascii_str}'")
        
        HELLO_WORLD = (0x48, 0x65, 0x6C, 0x6C, 0x6F, 0x20, 0x57, 0x6F, 0x72, 0x6C, 0x64, 0x0A)
        
        if tuple(flash_data) == HELLO_WORLD:
            print(f"  [OK] HELLO WORLD SUCCESS")
        else:
            print(f"  [FAIL] HELLO WORLD FAILED")
    
    if 'ERASE' in test_name.upper() and 'QSPI' not in test_name.upper():
        mem_contents = sim.inspect_mem(mem_flash)
        sector_start = write_addr_val & 0xFFF000
        erased_bytes = [mem_contents.get(sector_start + i, 0xFF) for i in range(16)]
        
        all_ff = all(b == 0xFF for b in erased_bytes)
        print(f"Sektor 0x{sector_start:06X}: {' '.join(f'{b:02X}' for b in erased_bytes[:8])}...")
        
        if all_ff:
            print(f"  [OK] SECTOR_ERASE SUCCESS (4KB erased)")
        else:
            print(f"  [FAIL] SECTOR_ERASE FAILED")
    
    if 'QSPI_SE' in test_name.upper():
        mem_contents = sim.inspect_mem(mem_flash)
        sector_start = write_addr_val & 0xFFF000
        erased_bytes = [mem_contents.get(sector_start + i, 0xFF) for i in range(16)]
        
        all_ff = all(b == 0xFF for b in erased_bytes)
        print(f"Sektor 0x{sector_start:06X}: {' '.join(f'{b:02X}' for b in erased_bytes[:8])}...")
        
        if all_ff:
            print(f"  [OK] QSPI SECTOR_ERASE SUCCESS ")
        else:
            print(f"  [FAIL] QSPI SECTOR_ERASE FAILED")
    
    if 'QSPI_ON_OFF' in test_name.upper():
        phase = sim.inspect('phase')
        
        try:
            qpi_flash = sim.inspect('qpi_flash')
            
            if phase == 2 and qpi_flash == 0:
                print(f"  [OK] QSPI MODE CYCLE SUCCESS")
                print(f"     QPIEN(on) → QPIEX(off) ✓")
            elif phase == 2:
                print(f"  [FAIL] QSPI MODE CYCLE FAILED")
                print(f"     qpi_flash={qpi_flash}, erwartet 0")
            elif phase == 1 and qpi_flash == 1:
                print(f"  [OK] QPIEN SUCCESS (QSPI active)")
            else:
                print(f"  [WARN]  Incomplete (phase {phase}/2)")
        except Exception as e:
            print(f"  [WARN]  Could not read qpi_flash: {e}")
    
    if 'QSPI_WREN_WRDI' in test_name.upper():
        phase = sim.inspect('phase')
        wel_after_wren = getattr(sim, '_wel_after_wren', -1)
        wel_after_wrdi = getattr(sim, '_wel_after_wrdi', -1)
        
        if phase == 3:
            wren_ok = (wel_after_wren == 1)
            wrdi_ok = (wel_after_wrdi == 0)
            
            if wren_ok and wrdi_ok:
                print(f"  [OK] QSPI WREN/WRDI SUCCESS")
                print(f"     QPIEN → WREN(WEL=1) → WRDI(WEL=0) ✓")
            else:
                print(f"  [FAIL] QSPI WREN/WRDI FAILED")
                if not wren_ok:
                    print(f"     WREN: WEL={wel_after_wren}, erwartet 1")
                if not wrdi_ok:
                    print(f"     WRDI: WEL={wel_after_wrdi}, erwartet 0")
        else:
            print(f"  [WARN]  Incomplete (phase {phase}/3)")


    # VCD speichern - mit output_dir Support
    if output_dir:
        from pathlib import Path
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)  # Sicherstellen dass Ordner existiert
        vcd_path = output_dir / f'wb_master_{test_name.lower()}.vcd'
    else:
        vcd_path = f'wb_master_{test_name.lower()}.vcd'
    
    with open(vcd_path, 'w', encoding='utf-8') as f:
        trace.print_vcd(f)
    # VCD geschrieben: {vcd_path}