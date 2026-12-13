# wb_master_qspi_hello_world.py
# QSPI PAGE_PROGRAM für "Hello World\n" (12 Bytes)
# 
# Sequenz:
# 1. QPIEN (0x38) im SPI-Mode → aktiviert QSPI
# 2. WREN + PAGE_PROGRAM @ QSPI → schreibt 12 Bytes (4× schneller!)
# 3. WIP-Polling @ QSPI → wartet bis Flash fertig
#
# Timing:
# - QPIEN @ SPI: 1 Byte = 32 Takte
# - PP @ QSPI: 16 Bytes (1 WREN + 1 PP + 3 Addr + 12 Data) = 128 Takte
#   (statt 512 Takte @ SPI!)
# - Gesamt: ~400 Zyklen (statt ~1538 @ SPI!)

import pyrtl as pl

# Wishbone-/SPI-Adressen
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40  # [0:1]=proto: 0=SPI, 2=QSPI
ADR_CS      = 0x14  # csdef Register
ADR_TXDATA  = 0x48
ADR_RXDATA  = 0x4C

# FSM-States
S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_DONE = 0, 1, 2, 3, 4

# Commands
CMD_QPIEN = 0x38  # Enter QPI Mode
CMD_WREN  = 0x06  # Write Enable
CMD_PP    = 0x02  # Page Program
CMD_RDSR1 = 0x05  # Read Status Register 1

# "Hello World\n" als 12 Bytes (hardcoded)
HELLO_WORLD_DATA = [
    0x48,  # 'H'
    0x65,  # 'e'
    0x6C,  # 'l'
    0x6C,  # 'l'
    0x6F,  # 'o'
    0x20,  # ' '
    0x57,  # 'W'
    0x6F,  # 'o'
    0x72,  # 'r'
    0x6C,  # 'l'
    0x64,  # 'd'
    0x0A,  # '\n'
]


def build_wb_master_qspi_hello_world():
    """
    QSPI PAGE_PROGRAM Wishbone Master für "Hello World\n" (12 Bytes, hardcoded)
    
    Inputs:
    - start, clkdiv
    - write_addr: 24-bit Programmier-Adresse
    
    Outputs:
    - done, ok, busy
    - phase: 0=idle, 1=QPIEN done, 2=PP done, 3=WIP clear (done)
    """
    
    # ---------- I/O ----------
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    write_addr = pl.Input(24, 'write_addr')

    done  = pl.Output(1, 'wbm_done')
    ok    = pl.Output(1, 'wbm_ok')
    busy  = pl.Output(1, 'wbm_busy')
    phase = pl.Output(2, 'phase')  # 0=idle, 1=QPIEN, 2=PP done, 3=WIP clear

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
    r_write_addr = pl.Register(24, 'r_write_addr')
    state        = pl.Register(3,  'r_state')
    step         = pl.Register(8,  'r_step')

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Adress-Bytes extrahieren
    addr_byte2 = r_write_addr[16:24]  # A23-A16
    addr_byte1 = r_write_addr[8:16]   # A15-A8
    addr_byte0 = r_write_addr[0:8]    # A7-A0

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
    # PHASE 0: Setup + QPIEN - Steps 0-8
    # PHASE 1: WREN + PP @ QSPI - Steps 19-56
    # PHASE 2: WIP-Polling @ QSPI - Steps 59-88
    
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

        # ========== WREN + PAGE_PROGRAM @ QSPI - Steps 21-56 ==========
        # TX: WREN + PP + Addr + 12 Data (alles ins FIFO!)
        with step == 21:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_WREN; t_we |= 1; t_issue |= 1  # WREN
        with step == 22:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_PP;   t_we |= 1; t_issue |= 1  # PP
        with step == 23:
            t_addr |= ADR_TXDATA; t_wdat |= addr2_zext; t_we |= 1; t_issue |= 1  # A[23:16]
        with step == 24:
            t_addr |= ADR_TXDATA; t_wdat |= addr1_zext; t_we |= 1; t_issue |= 1  # A[15:8]
        with step == 25:
            t_addr |= ADR_TXDATA; t_wdat |= addr0_zext; t_we |= 1; t_issue |= 1  # A[7:0]
        
        # 12 Data Bytes ins FIFO
        with step == 26:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[0]; t_we |= 1; t_issue |= 1  # 'H'
        with step == 27:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[1]; t_we |= 1; t_issue |= 1  # 'e'
        with step == 28:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[2]; t_we |= 1; t_issue |= 1  # 'l'
        with step == 29:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[3]; t_we |= 1; t_issue |= 1  # 'l'
        with step == 30:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[4]; t_we |= 1; t_issue |= 1  # 'o'
        with step == 31:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[5]; t_we |= 1; t_issue |= 1  # ' '
        with step == 32:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[6]; t_we |= 1; t_issue |= 1  # 'W'
        with step == 33:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[7]; t_we |= 1; t_issue |= 1  # 'o'
        with step == 34:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[8]; t_we |= 1; t_issue |= 1  # 'r'
        with step == 35:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[9]; t_we |= 1; t_issue |= 1  # 'l'
        with step == 36:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[10]; t_we |= 1; t_issue |= 1  # 'd'
        with step == 37:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[11]; t_we |= 1; t_issue |= 1  # '\n'
        
        # Ein Frame für alles: CS low, warte, CS high
        with step == 38:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (39-55) - warte auf 17 Bytes @ QSPI (1 WREN + 1 PP + 3 addr + 12 data)
        with (step >= 39) & (step < 56):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 56:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=2

        # ========== WIP-Polling @ QSPI - Steps 59-88 ==========
        with step == 59:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        
        with step == 60:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_RDSR1; t_we |= 1; t_issue |= 1  # RDSR1 cmd
        with step == 61:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy für SR1
        with step == 62:
            t_addr |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # Poll RX (steps 63-87)
        with (step >= 63) & (step < 88):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 88:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → restart poll

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    wip_bit = r_rdword[0]  # WIP = Bit 0 von SR1

    with pl.conditional_assignment:
        # ========== IDLE ==========
        with state == S_IDLE:
            with start_edge:
                state.next |= S_ISSUE
                r_busy.next |= 1
                r_write_addr.next |= write_addr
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
            r_write_addr.next |= r_write_addr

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
            r_write_addr.next |= r_write_addr

        # ========== POSTACK ==========
        
        # RX Flush (step 3, 19, 59)
        with (state == S_POSTACK) & ((step == 3) | (step == 19) | (step == 59)):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step+1, falsecase=step)

        # RX-Polling Loops
        # QPIEN (6-7)
        with (state == S_POSTACK) & (step >= 6) & (step < 8):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step, falsecase=step+1)

        # PP RX-Polling (39-55) - warte auf 17 Bytes
        with (state == S_POSTACK) & (step >= 39) & (step < 56) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        with (state == S_POSTACK) & (step >= 39) & (step < 56) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1  # Nächster Poll-Step

        # WIP-Polling (63-87)
        with (state == S_POSTACK) & (step >= 63) & (step < 88) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        # WIP noch gesetzt → restart poll
        with (state == S_POSTACK) & (step >= 63) & (step < 88) & ~empty & wip_bit:
            state.next |= S_ISSUE
            step.next  |= 59  # Zurück zu RDSR1 start

        # WIP clear → CS high und fertig
        with (state == S_POSTACK) & (step >= 63) & (step < 88) & ~empty & ~wip_bit:
            state.next |= S_ISSUE
            step.next  |= 88

        # Phase Transitions
        with (state == S_POSTACK) & (step == 8):   # QPIEN done → PP
            state.next |= S_ISSUE
            step.next |= 19
            r_phase.next |= 1
        
        with (state == S_POSTACK) & (step == 56):  # PP done → WIP-Poll
            state.next |= S_ISSUE
            step.next |= 59
            r_phase.next |= 2
        
        with (state == S_POSTACK) & (step == 88):  # WIP clear → DONE
            state.next |= S_DONE
            r_phase.next |= 3
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Default: normale Steps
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
        'write_addr': write_addr,
        'done': done, 'ok': ok, 'busy': busy,
        'phase': phase,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }