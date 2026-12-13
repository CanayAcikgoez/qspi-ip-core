import sys
import pyrtl as pl

# ---------------- Wishbone-/SPI-Adressen wie im Design ----------------
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40
ADR_CS      = 0x14  # CS nun auf 0x14 (csdef Register)
ADR_TXDATA  = 0x48
ADR_RXDATA  = 0x4C

# ---------------- Gemeinsame FSM-States ----------------
S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_DONE = 0, 1, 2, 3, 4



# ============================================================================
# RDSR1 Lesen
# ============================================================================
def build_wb_master_rdsr1():
    """
    Wishbone Master für RDSR1 (Read Status Register 1) - 0x05
    Fixed version mit korrekter conditional_assignment Struktur
    """
    # ---------- I/O ----------
    start   = pl.Input(1,  'wbm_start')
    clkdiv  = pl.Input(16, 'wbm_clkdiv')

    done    = pl.Output(1, 'wbm_done')
    ok      = pl.Output(1, 'wbm_ok')
    busy    = pl.Output(1, 'wbm_busy')
    sr1_out = pl.Output(8, 'sr1')

    # Wishbone Master Signale
    wb_addr_o  = pl.WireVector(32, 'wb_addr_o')
    wb_data_o  = pl.WireVector(32, 'wb_data_o')
    wb_we_o    = pl.WireVector(1,  'wb_we_o')
    wb_stb_o   = pl.WireVector(1,  'wb_stb_o')
    wb_data_i  = pl.WireVector(32, 'wb_data_i')
    wb_ack_i   = pl.WireVector(1,  'wb_ack_i')

    # Register
    r_adr   = pl.Register(32, 'r_adr');    wb_addr_o <<= r_adr
    r_wdat  = pl.Register(32, 'r_wdat');   wb_data_o <<= r_wdat
    r_we    = pl.Register(1,  'r_we');     wb_we_o   <<= r_we
    r_stb   = pl.Register(1,  'r_stb');    wb_stb_o  <<= r_stb

    r_done  = pl.Register(1, 'r_done');    done <<= r_done
    r_ok    = pl.Register(1, 'r_ok');      ok   <<= r_ok
    r_busy  = pl.Register(1, 'r_busy');    busy <<= r_busy
    r_sr1   = pl.Register(8, 'r_sr1');     sr1_out <<= r_sr1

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

    # Schrittdefinition für RDSR1
    with pl.conditional_assignment:
        # Setup (0..2)
        with step == 0:
            t_addr  |= ADR_SCKDIV;   t_wdat |= clkdiv_zext32;   t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr  |= ADR_SCKMODE;  t_wdat |= 0;               t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr  |= ADR_FMT;      t_wdat |= 0x00080000;      t_we |= 1; t_issue |= 1  # SPI Mode

        # RX Flush (3)
        with step == 3:
            t_addr  |= ADR_RXDATA;   t_we   |= 0;               t_issue |= 1; t_capture |= 1

        # RDSR1: 0x05 + Dummy (4..5)
        with step == 4:
            t_addr  |= ADR_TXDATA;   t_wdat |= 0x05;            t_we |= 1; t_issue |= 1
        with step == 5:
            t_addr  |= ADR_TXDATA;   t_wdat |= 0x00;            t_we |= 1; t_issue |= 1

        # CS low (6)
        with step == 6:
            t_addr  |= ADR_CS;       t_wdat |= 0;               t_we |= 1; t_issue |= 1  # csdef=0

        # Poll RXDATA (7..38)
        with (step >= 7) & (step < 39):
            t_addr  |= ADR_RXDATA;   t_we   |= 0;               t_issue |= 1; t_capture |= 1

        # CS high (59)
        with step == 59:
            t_addr  |= ADR_CS;       t_wdat |= 1;               t_we |= 1; t_issue |= 1  # csdef=1

        # Default
        with pl.otherwise:
            t_addr   |= 0;  t_wdat |= 0;  t_we |= 0;  t_issue |= 0;  t_capture |= 0

    # Kurzformen
    empty = r_rdword[31]
    data8 = r_rdword[0:8]

    # ========== FSM: ALLES in EINEM conditional_assignment Block ==========
    with pl.conditional_assignment:
        # ========== S_IDLE ==========
        with state == S_IDLE:
            with start_edge:
                state.next |= S_ISSUE
                r_busy.next |= 1
            with ~start_edge:
                state.next |= S_IDLE
                r_busy.next |= 0
            # Reset
            r_done.next |= 0;  r_ok.next   |= 0
            r_stb.next  |= 0;  r_we.next   |= 0
            r_adr.next  |= 0;  r_wdat.next |= 0
            step.next   |= 0;  rx_cnt.next |= 0
            skipped_first.next |= 0
            r_rdword.next |= 0;  r_sr1.next |= 0

        # ========== S_ISSUE ==========
        with state == S_ISSUE:
            with t_issue:
                state.next  |= S_WAITACK
                r_adr.next  |= t_addr
                r_wdat.next |= t_wdat
                r_we.next   |= t_we
                r_stb.next  |= 1
            with ~t_issue:
                state.next  |= S_POSTACK
            # Hold
            r_done.next |= r_done;  r_ok.next   |= r_ok;  r_busy.next |= r_busy
            step.next   |= step;    rx_cnt.next |= rx_cnt
            skipped_first.next |= skipped_first
            r_rdword.next |= r_rdword;  r_sr1.next |= r_sr1

        # ========== S_WAITACK ==========
        with state == S_WAITACK:
            with wb_ack_i:
                state.next |= S_POSTACK
                r_stb.next |= 0
                r_we.next  |= 0
                with t_capture:
                    r_rdword.next |= wb_data_i
            with ~wb_ack_i:
                state.next |= S_WAITACK
            # Hold
            r_adr.next  |= r_adr;   r_wdat.next |= r_wdat
            r_done.next |= r_done;  r_ok.next   |= r_ok;  r_busy.next |= r_busy
            step.next   |= step;    rx_cnt.next |= rx_cnt
            skipped_first.next |= skipped_first
            r_sr1.next  |= r_sr1

        # ========== S_POSTACK - Flush (step 3) ==========
        with (state == S_POSTACK) & (step == 3):
            state.next |= S_ISSUE
            with empty:
                step.next |= 4
            with ~empty:
                step.next |= 3

        # ========== S_POSTACK - Poll empty (7..38) ==========
        with (state == S_POSTACK) & (step >= 7) & (step < 39) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # nochmal poll

        # ========== S_POSTACK - Poll !empty, erstes Byte verwerfen ==========
        with (state == S_POSTACK) & (step >= 7) & (step < 39) & ~empty & ~skipped_first:
            state.next |= S_ISSUE
            step.next  |= step + 1
            skipped_first.next |= 1

        # ========== S_POSTACK - Poll !empty, SR1 auslesen ==========
        with (state == S_POSTACK) & (step >= 7) & (step < 39) & ~empty & skipped_first:
            state.next |= S_ISSUE
            step.next  |= 59
            r_sr1.next |= data8

        # ========== S_POSTACK - Auto++ für Setup/TX/CS low ==========
        with (state == S_POSTACK) & ((step < 3) | ((step >= 4) & (step <= 6))):
            state.next |= S_ISSUE
            step.next  |= step + 1

        # ========== S_POSTACK - CS high (59) → DONE ==========
        with (state == S_POSTACK) & (step == 59):
            state.next  |= S_DONE
            r_busy.next |= 0
            r_done.next |= 1
            r_ok.next   |= 1

        # ========== S_DONE ==========
        with state == S_DONE:
            with ~start:
                r_done.next |= 0
                r_ok.next   |= 0
                state.next  |= S_IDLE

        # ========== OTHERWISE: Hold alles ==========
        with pl.otherwise:
            state.next |= state
            r_adr.next  |= r_adr;   r_wdat.next |= r_wdat
            r_we.next   |= r_we;    r_stb.next  |= r_stb
            r_done.next |= r_done;  r_ok.next   |= r_ok;  r_busy.next |= r_busy
            step.next   |= step;    rx_cnt.next |= rx_cnt
            skipped_first.next |= skipped_first
            r_rdword.next |= r_rdword;  r_sr1.next |= r_sr1

    return {
        'start': start, 'clkdiv': clkdiv,
        'done': done, 'ok': ok, 'busy': busy,
        'sr1': sr1_out,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }