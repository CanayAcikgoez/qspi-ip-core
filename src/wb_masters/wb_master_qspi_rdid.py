# wb_master_qspi_rdid.py
# QSPI RDID Test
# 
# Sequenz:
# 1. QPIEN (0x38) im SPI-Mode → aktiviert QSPI
# 2. RDID (0x9F) im QSPI-Mode → liest ID (4× schneller!)
# 3. Verify: [0x01, 0x60, 0x19]
#
# Timing:
# - QPIEN @ SPI: 1 Byte = 32 Takte
# - RDID @ QSPI: 4 Bytes (Cmd + 3 Dummies) = 32 Takte total
#   (statt 128 Takte @ SPI!)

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
CMD_RDID  = 0x9F  # Read ID


def build_wb_master_qspi_rdid():
    """
    QSPI RDID Wishbone Master
    
    Inputs:
    - start, clkdiv
    
    Outputs:
    - done, ok, busy
    - rdid_rx0, rdid_rx1, rdid_rx2: Flash ID Bytes
    """
    
    # ---------- I/O ----------
    start   = pl.Input(1,  'wbm_start')
    clkdiv  = pl.Input(16, 'wbm_clkdiv')

    done    = pl.Output(1, 'wbm_done')
    ok      = pl.Output(1, 'wbm_ok')
    busy    = pl.Output(1, 'wbm_busy')
    
    rdid_rx0 = pl.Output(8, 'rdid_rx0')  # Manufacturer ID (0x01)
    rdid_rx1 = pl.Output(8, 'rdid_rx1')  # Device ID 1 (0x60)
    rdid_rx2 = pl.Output(8, 'rdid_rx2')  # Device ID 2 (0x19)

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
    
    r_rdid_rx0 = pl.Register(8, 'r_rdid_rx0'); rdid_rx0 <<= r_rdid_rx0
    r_rdid_rx1 = pl.Register(8, 'r_rdid_rx1'); rdid_rx1 <<= r_rdid_rx1
    r_rdid_rx2 = pl.Register(8, 'r_rdid_rx2'); rdid_rx2 <<= r_rdid_rx2

    # Hilfssignale
    start_q = pl.Register(1, 'r_start_q')
    start_q.next <<= start
    start_edge = start & ~start_q

    r_rdword = pl.Register(32, 'r_rdword')
    state    = pl.Register(3,  'r_state')
    step     = pl.Register(8,  'r_step')
    rx_cnt   = pl.Register(3,  'r_rx_cnt')
    skipped_first = pl.Register(1, 'r_skipped_first')

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Transaktions-Signale
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    # ---------- Step-Definition ----------
    # PHASE 1: Setup + QPIEN (SPI Mode) - Steps 0-8
    # PHASE 2: RDID (QSPI Mode) - Steps 19-33
    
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
        
        # RX-Polling (6-7) - warte auf 1 Byte @ SPI
        with (step >= 6) & (step < 8):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 8:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1)

        # ========== RX Flush + QSPI Mode - Steps 19-20 ==========
        with step == 19:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        with step == 20:
            t_addr |= ADR_FMT;    t_wdat |= 0x00080002; t_we |= 1; t_issue |= 1  # QSPI Mode

        # ========== RDID (QSPI Mode) - Steps 21-33 ==========
        # TX: RDID + 3 Dummies = 4 Bytes
        with step == 21:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_RDID; t_we |= 1; t_issue |= 1
        with step == 22:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 1
        with step == 23:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 2
        with step == 24:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 3
        
        with step == 25:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (26-32) - warte auf 4 Bytes @ QSPI
        with (step >= 26) & (step < 33):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 33:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → DONE

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    data8 = r_rdword[0:8]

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
            step.next   |= 0; rx_cnt.next |= 0
            skipped_first.next |= 0
            r_rdword.next |= 0
            r_rdid_rx0.next |= 0; r_rdid_rx1.next |= 0; r_rdid_rx2.next |= 0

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
            step.next   |= step; rx_cnt.next |= rx_cnt
            skipped_first.next |= skipped_first
            r_rdword.next |= r_rdword
            r_rdid_rx0.next |= r_rdid_rx0; r_rdid_rx1.next |= r_rdid_rx1; r_rdid_rx2.next |= r_rdid_rx2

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
            step.next   |= step; rx_cnt.next |= rx_cnt
            skipped_first.next |= skipped_first
            r_rdid_rx0.next |= r_rdid_rx0; r_rdid_rx1.next |= r_rdid_rx1; r_rdid_rx2.next |= r_rdid_rx2

        # ========== POSTACK ==========
        
        # RX Flush (step 3, 19)
        with (state == S_POSTACK) & ((step == 3) | (step == 19)):
            state.next |= S_ISSUE
            with empty:   step.next |= step + 1
            with ~empty:  step.next |= step

        # QPIEN RX-Polling (6-7)
        with (state == S_POSTACK) & (step >= 6) & (step < 8) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        with (state == S_POSTACK) & (step >= 6) & (step < 8) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # CS high nach QPIEN → jump to RDID (step 8)
        with (state == S_POSTACK) & (step == 8):
            state.next |= S_ISSUE
            step.next  |= 19

        # RDID RX-Polling (26-32)
        with (state == S_POSTACK) & (step >= 26) & (step < 33) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        
        # Skip first byte (Echo vom RDID Command)
        with (state == S_POSTACK) & (step >= 26) & (step < 33) & ~empty & ~skipped_first:
            state.next |= S_ISSUE
            step.next  |= step + 1
            skipped_first.next |= 1
        
        # Sammle 3 ID Bytes
        with (state == S_POSTACK) & (step >= 26) & (step < 33) & ~empty & skipped_first & (rx_cnt == 0):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= 1
            r_rdid_rx0.next |= data8
        
        with (state == S_POSTACK) & (step >= 26) & (step < 33) & ~empty & skipped_first & (rx_cnt == 1):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= 2
            r_rdid_rx1.next |= data8
        
        with (state == S_POSTACK) & (step >= 26) & (step < 33) & ~empty & skipped_first & (rx_cnt == 2):
            state.next |= S_ISSUE
            step.next  |= 33  # Jump to CS high
            rx_cnt.next |= 3
            r_rdid_rx2.next |= data8

        # CS high nach RDID → DONE (step 33)
        with (state == S_POSTACK) & (step == 33):
            state.next |= S_DONE
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Normal steps (0-2, 4-5, 20-25)
        with (state == S_POSTACK) & (((step >= 0) & (step < 3)) |
                                     ((step >= 4) & (step <= 5)) |
                                     ((step >= 20) & (step <= 25))):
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
        'rdid_rx0': rdid_rx0, 'rdid_rx1': rdid_rx1, 'rdid_rx2': rdid_rx2,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }