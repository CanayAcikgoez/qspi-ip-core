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
# WREN – eigenständiger WB-Master (nur dieses Kommando)
# ============================================================================

def build_wb_master_wren():   
    # ---------- I/O ----------
    start   = pl.Input(1,  'wbm_start')
    clkdiv  = pl.Input(16, 'wbm_clkdiv')
    done    = pl.Output(1, 'wbm_done')
    ok      = pl.Output(1, 'wbm_ok')
    busy    = pl.Output(1, 'wbm_busy')

    # Wishbone (Master)
    wb_addr_o  = pl.WireVector(32, 'wb_addr_o')
    wb_data_o  = pl.WireVector(32, 'wb_data_o')
    wb_we_o    = pl.WireVector(1,  'wb_we_o')
    wb_stb_o   = pl.WireVector(1,  'wb_stb_o')
    wb_data_i  = pl.WireVector(32, 'wb_data_i')
    wb_ack_i   = pl.WireVector(1,  'wb_ack_i')

    # ---------- Register ----------
    r_adr  = pl.Register(32, 'r_adr');   wb_addr_o <<= r_adr
    r_wdat = pl.Register(32, 'r_wdat');  wb_data_o <<= r_wdat
    r_we   = pl.Register(1,  'r_we');    wb_we_o   <<= r_we
    r_stb  = pl.Register(1,  'r_stb');   wb_stb_o  <<= r_stb

    r_done = pl.Register(1, 'r_done'); done <<= r_done
    r_ok   = pl.Register(1, 'r_ok');   ok   <<= r_ok
    r_busy = pl.Register(1, 'r_busy'); busy <<= r_busy

    start_q = pl.Register(1, 'r_start_q'); start_q.next <<= start
    start_edge = start & ~start_q

    r_rdword = pl.Register(32, 'r_rdword')
    state    = pl.Register(3,  'r_state')
    step     = pl.Register(8,  'r_step')

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Ziel-„Transaktion“
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    with pl.conditional_assignment:
        # SETUP 0..2
        with step == 0:
            t_addr   |= ADR_SCKDIV;   t_wdat |= clkdiv_zext32; t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr   |= ADR_SCKMODE;  t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr   |= ADR_FMT;      t_wdat |= 0x00080000; t_we |= 1; t_issue |= 1  # SPI Mode

        # WREN op + CS low + Mini-Wait (RX-lesen als NOP) + CS high
        with step == 3:
            t_addr  |= ADR_TXDATA; t_wdat |= 0x06; t_we |= 1; t_issue |= 1   # WREN
        with step == 4:
            t_addr  |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1   # CS low (csdef=0)
        with step == 5:
            t_addr  |= ADR_RXDATA; t_we   |= 0;    t_issue |= 1; t_capture |= 1  # 1x NOP-Read
        with step == 6:
            t_addr  |= ADR_CS;     t_wdat |= 1;    t_we |= 1; t_issue |= 1   # CS high (csdef=1)

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    
    with pl.conditional_assignment:
        # IDLE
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

        # ISSUE
        with state == S_ISSUE:
            with t_issue:
                state.next |= S_WAITACK
                r_adr.next  |= t_addr
                r_wdat.next |= t_wdat
                r_we.next   |= t_we
                r_stb.next  |= 1
            with ~t_issue:
                state.next |= S_POSTACK

        # WAITACK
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

        # POSTACK - mit RX-Polling Loop!
        with (state == S_POSTACK) & (step <= 2):
            state.next |= S_ISSUE
            step.next  |= step + 1

        with (state == S_POSTACK) & (step == 3):
            state.next |= S_ISSUE
            step.next  |= 4

        with (state == S_POSTACK) & (step == 4):
            state.next |= S_ISSUE
            step.next  |= 5

        # RX-Polling Loop bei Step 5 - warte bis Daten ankommen!
        with (state == S_POSTACK) & (step == 5):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step, falsecase=step+1)

        with (state == S_POSTACK) & (step == 6):
            state.next |= S_DONE
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # DONE
        with state == S_DONE:
            with ~start:
                state.next |= S_IDLE
                r_done.next |= 0; r_ok.next |= 0
            with start:
                state.next |= S_DONE

    return {
        'start': start, 'clkdiv': clkdiv,
        'done': done, 'ok': ok, 'busy': busy,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }