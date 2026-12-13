# wb_master_qspi_on_off.py
# QSPI Enable/Disable Test
# 
# Sequenz:
# 1. QPIEN (0x38) im SPI-Mode → aktiviert QSPI Mode im Flash
# 2. QPIEX (0xF5) im QSPI-Mode → deaktiviert QSPI Mode
#
# Timing:
# - SPI: 1 Bit/Takt → 8 Bits = 32 Takte (4 Takte/Bit wegen CLKDIV)
# - QSPI: 4 Bits/Takt → 8 Bits = 8 Takte (4 Takte/2 Nibbles wegen CLKDIV)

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
CMD_QPIEX = 0xF5  # Exit QPI Mode


def build_wb_master_qspi_on_off():
    """
    QSPI Enable/Disable Wishbone Master
    
    Inputs:
    - start, clkdiv
    
    Outputs:
    - done, ok, busy
    - phase: 0=idle, 1=QPIEN done, 2=QPIEX done
    """
    
    # ---------- I/O ----------
    start   = pl.Input(1,  'wbm_start')
    clkdiv  = pl.Input(16, 'wbm_clkdiv')

    done    = pl.Output(1, 'wbm_done')
    ok      = pl.Output(1, 'wbm_ok')
    busy    = pl.Output(1, 'wbm_busy')
    phase   = pl.Output(2, 'phase')  # 0=idle, 1=after QPIEN, 2=after QPIEX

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

    r_rdword = pl.Register(32, 'r_rdword')
    state    = pl.Register(3,  'r_state')
    step     = pl.Register(8,  'r_step')

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Transaktions-Signale
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    # ---------- Step-Definition ----------
    # PHASE 1: Setup + QPIEN (SPI Mode) - Steps 0-8
    # PHASE 2: QPIEX (QSPI Mode) - Steps 19-24
    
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
        
        # RX-Polling (6-7) - warte auf 1 Byte @ SPI (32 Takte → 1 RX Byte)
        with (step >= 6) & (step < 8):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 8:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=1

        # ========== RX Flush vor QPIEX - Step 19 ==========
        with step == 19:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1

        # ========== QPIEX (QSPI Mode) - Steps 20-24 ==========
        with step == 20:
            t_addr |= ADR_FMT;    t_wdat |= 0x00080002; t_we |= 1; t_issue |= 1  # QSPI Mode
        with step == 21:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_QPIEX; t_we |= 1; t_issue |= 1
        with step == 22:
            t_addr |= ADR_CS;     t_wdat |= 0;         t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (23) - warte auf 1 Byte @ QSPI (8 Takte → 1 RX Byte)
        with step == 23:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 24:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=2 → DONE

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

        # ========== POSTACK ==========
        
        # RX Flush (step 3, 19)
        with (state == S_POSTACK) & ((step == 3) | (step == 19)):
            state.next |= S_ISSUE
            with empty:   step.next |= step + 1
            with ~empty:  step.next |= step  # nochmal

        # QPIEN RX-Polling (6-7)
        with (state == S_POSTACK) & (step >= 6) & (step < 8) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        with (state == S_POSTACK) & (step >= 6) & (step < 8) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # CS high nach QPIEN → phase=1, jump to QPIEX (step 8)
        with (state == S_POSTACK) & (step == 8):
            state.next |= S_ISSUE
            step.next  |= 19
            r_phase.next |= 1

        # QPIEX RX-Polling (23)
        with (state == S_POSTACK) & (step == 23) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        with (state == S_POSTACK) & (step == 23) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # CS high nach QPIEX → phase=2, DONE (step 24)
        with (state == S_POSTACK) & (step == 24):
            state.next |= S_DONE
            r_phase.next |= 2
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Normal steps (0-2, 4-5, 20-22)
        with (state == S_POSTACK) & (((step >= 0) & (step < 3)) |
                                     ((step >= 4) & (step <= 5)) |
                                     ((step >= 20) & (step <= 22))):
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
        'done': done, 'ok': ok, 'busy': busy,
        'phase': phase,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }