# wb_master_qspi_se.py
# QSPI SECTOR_ERASE Test
# 
# Sequenz:
# 1. QPIEN (0x38) im SPI-Mode → aktiviert QSPI
# 2. WREN (0x06) im QSPI-Mode → setzt WEL (notwendig!)
# 3. SE (0x20) im QSPI-Mode → löscht 4KB Sektor + 3 Byte Adresse
#
# Timing:
# - QPIEN @ SPI: 1 Byte = 32 Takte
# - WREN @ QSPI: 1 Byte = 8 Takte
# - SE @ QSPI: 4 Bytes (Cmd + 3 Addr) = 16 Takte (statt 128 @ SPI!)

import pyrtl as pl

# Wishbone-/SPI-Adressen
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40  # [0:1]=proto: 0=SPI, 2=QSPI; [2]=lsb_first
ADR_CS      = 0x14  # csdef Register
ADR_TXDATA  = 0x48
ADR_RXDATA  = 0x4C

# FSM-States
S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_DONE = 0, 1, 2, 3, 4

# Commands
CMD_QPIEN = 0x38  # Enter QPI Mode
CMD_WREN  = 0x06  # Write Enable
CMD_SE    = 0x20  # Sector Erase


def build_wb_master_qspi_se():
    """
    QSPI SECTOR_ERASE Wishbone Master
    
    Inputs:
    - start, clkdiv
    - erase_addr (24-bit Adresse des zu löschenden Sektors)
    
    Outputs:
    - done, ok, busy
    - phase: 0=idle, 1=QPIEN done, 2=WREN done, 3=SE done
    """
    
    # ---------- I/O ----------
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    erase_addr = pl.Input(24, 'erase_addr')  # 24-bit Flash-Adresse

    done    = pl.Output(1, 'wbm_done')
    ok      = pl.Output(1, 'wbm_ok')
    busy    = pl.Output(1, 'wbm_busy')
    phase   = pl.Output(2, 'phase')  # 0=idle, 1=QPIEN, 2=WREN, 3=SE done

    # Wishbone Master Interface
    wb_addr_o  = pl.WireVector(32, 'wb_addr_o')
    wb_data_o  = pl.WireVector(32, 'wb_data_o')
    wb_we_o    = pl.WireVector(1,  'wb_we_o')
    wb_stb_o   = pl.WireVector(1,  'wb_stb_o')
    wb_data_i  = pl.WireVector(32, 'wb_data_i')
    wb_ack_i   = pl.WireVector(1,  'wb_ack_i')

    # ---------- Register ----------
    r_adr   = pl.Register(32, 'r_adr');    wb_addr_o <<= r_adr
    r_wdat  = pl.Register(32, 'r_wdat');   wb_data_o <<= r_wdat
    r_we    = pl.Register(1,  'r_we');     wb_we_o   <<= r_we
    r_stb   = pl.Register(1,  'r_stb');    wb_stb_o  <<= r_stb

    r_done  = pl.Register(1, 'r_done');    done <<= r_done
    r_ok    = pl.Register(1, 'r_ok');      ok   <<= r_ok
    r_busy  = pl.Register(1, 'r_busy');    busy <<= r_busy
    r_phase = pl.Register(2, 'r_phase');   phase <<= r_phase

    # Hilfssignale
    start_q = pl.Register(1, 'r_start_q')
    start_q.next <<= start
    start_edge = start & ~start_q

    r_rdword     = pl.Register(32, 'r_rdword')
    r_erase_addr = pl.Register(24, 'r_erase_addr')
    state        = pl.Register(3,  'r_state')
    step         = pl.Register(8,  'r_step')

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Adress-Bytes extrahieren (MSB first: addr[23:16], addr[15:8], addr[7:0])
    addr_byte2 = r_erase_addr[16:24]  # High byte
    addr_byte1 = r_erase_addr[8:16]   # Mid byte
    addr_byte0 = r_erase_addr[0:8]    # Low byte

    # Zero-extend zu 32-bit für WB
    addr2_zext = pl.concat(pl.Const(0, bitwidth=24), addr_byte2)
    addr1_zext = pl.concat(pl.Const(0, bitwidth=24), addr_byte1)
    addr0_zext = pl.concat(pl.Const(0, bitwidth=24), addr_byte0)

    # Transaktions-Signale
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    # ---------- Step-Definition ----------
    # PHASE 0: Setup - Steps 0-3
    # PHASE 1: QPIEN (SPI Mode) - Steps 4-8
    # PHASE 2: WREN (QSPI Mode) - Steps 19-24
    # PHASE 3: SE (QSPI Mode) - Steps 29-37
    
    with pl.conditional_assignment:
        # ========== SETUP 0..3 ==========
        with step == 0:
            t_addr   |= ADR_SCKDIV;   t_wdat |= clkdiv_zext32; t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr   |= ADR_SCKMODE;  t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr   |= ADR_FMT;      t_wdat |= 0x00080000; t_we |= 1; t_issue |= 1  # SPI Mode
        with step == 3:
            t_addr   |= ADR_RXDATA;   t_we   |= 0; t_issue |= 1; t_capture |= 1  # RX Flush

        # ========== QPIEN (SPI Mode) - Steps 4-8 ==========
        with step == 4:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_QPIEN; t_we |= 1; t_issue |= 1
        with step == 5:
            t_addr |= ADR_CS;     t_wdat |= 0;         t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (6-7)
        with (step >= 6) & (step < 8):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 8:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=1

        # ========== RX Flush + QSPI Mode - Steps 19-20 ==========
        with step == 19:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        with step == 20:
            t_addr |= ADR_FMT;    t_wdat |= 0x00080002; t_we |= 1; t_issue |= 1  # QSPI Mode

        # ========== WREN (QSPI Mode) - Steps 21-24 ==========
        with step == 21:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_WREN; t_we |= 1; t_issue |= 1
        with step == 22:
            t_addr |= ADR_CS;     t_wdat |= 0;        t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (23)
        with step == 23:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 24:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=2

        # ========== RX Flush - Step 29 ==========
        with step == 29:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush

        # ========== SE (QSPI Mode) - Steps 30-37 ==========
        # TX: SE Command + 3 Address Bytes
        with step == 30:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_SE;     t_we |= 1; t_issue |= 1
        with step == 31:
            t_addr |= ADR_TXDATA; t_wdat |= addr2_zext; t_we |= 1; t_issue |= 1  # Addr[23:16]
        with step == 32:
            t_addr |= ADR_TXDATA; t_wdat |= addr1_zext; t_we |= 1; t_issue |= 1  # Addr[15:8]
        with step == 33:
            t_addr |= ADR_TXDATA; t_wdat |= addr0_zext; t_we |= 1; t_issue |= 1  # Addr[7:0]
        
        with step == 34:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (35-36) - warte auf 4 Bytes @ QSPI (16 Takte)
        with (step >= 35) & (step < 37):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 37:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=3 → DONE

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]

    with pl.conditional_assignment:
        # ========== IDLE ==========
        with state == S_IDLE:
            with start_edge:
                state.next |= S_ISSUE
                r_busy.next |= 1
                r_erase_addr.next |= erase_addr
            with ~start_edge:
                state.next |= S_IDLE
                r_busy.next |= 0
            r_done.next |= 0; r_ok.next |= 0
            r_stb.next  |= 0; r_we.next |= 0
            r_adr.next  |= 0; r_wdat.next |= 0
            step.next   |= 0
            r_rdword.next |= 0
            r_phase.next |= 0

        # ========== ISSUE ==========
        with state == S_ISSUE:
            with t_issue:
                state.next |= S_WAITACK
                r_adr.next  |= t_addr
                r_wdat.next |= t_wdat
                r_we.next   |= t_we
                r_stb.next  |= 1
            with ~t_issue:
                state.next |= S_POSTACK
            r_done.next |= r_done; r_ok.next |= r_ok; r_busy.next |= r_busy
            step.next   |= step
            r_rdword.next |= r_rdword
            r_phase.next |= r_phase
            r_erase_addr.next |= r_erase_addr

        # ========== WAITACK ==========
        with state == S_WAITACK:
            with wb_ack_i:
                state.next |= S_POSTACK
                r_stb.next  |= 0
                r_we.next   |= 0
                with t_capture:
                    r_rdword.next |= wb_data_i
            with ~wb_ack_i:
                state.next |= S_WAITACK
            r_adr.next  |= r_adr;  r_wdat.next |= r_wdat
            r_done.next |= r_done; r_ok.next   |= r_ok; r_busy.next |= r_busy
            step.next   |= step
            r_phase.next |= r_phase
            r_erase_addr.next |= r_erase_addr

        # ========== POSTACK ==========
        
        # RX Flush (step 3, 19, 29) - warte bis empty
        with (state == S_POSTACK) & ((step == 3) | (step == 19) | (step == 29)):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step+1, falsecase=step)

        # RX-Polling Loops - warte bis ~empty
        # QPIEN (6-7), WREN (23), SE (35-36)
        with (state == S_POSTACK) & (((step >= 6) & (step < 8)) | (step == 23) | ((step >= 35) & (step < 37))):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step, falsecase=step+1)

        # Phase Transitions
        with (state == S_POSTACK) & (step == 8):   # QPIEN done → WREN
            state.next |= S_ISSUE
            step.next |= 19
            r_phase.next |= 1
        
        with (state == S_POSTACK) & (step == 24):  # WREN done → SE
            state.next |= S_ISSUE
            step.next |= 29
            r_phase.next |= 2
        
        with (state == S_POSTACK) & (step == 37):  # SE done → DONE
            state.next |= S_DONE
            r_phase.next |= 3
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Default: normale Steps weiterzählen
        with state == S_POSTACK:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # ========== DONE ==========
        with state == S_DONE:
            with ~start:
                state.next |= S_IDLE
                r_done.next |= 0; r_ok.next |= 0
            with start:
                state.next |= S_DONE

    return {
        'start': start, 'clkdiv': clkdiv,
        'erase_addr': erase_addr,
        'done': done, 'ok': ok, 'busy': busy,
        'phase': phase,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }