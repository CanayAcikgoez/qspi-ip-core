# wb_master_pp.py
# PAGE_PROGRAM (0x02) Wishbone Master
# Vollständige Write-Sequenz:
#  1. WREN (0x06)
#  2. CS low
#  3. PP Command (0x02)
#  4. 24-bit Adresse (A23-A16, A15-A8, A7-A0)
#  5. Datenbytes (4 Bytes für Test)
#  6. CS high
#  7. WIP-Polling (RDSR1 bis WIP=0)

import sys
import pyrtl as pl

# Wishbone-/SPI-Adressen
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40  # [0:1]=proto: 0=SPI
ADR_CS      = 0x14  # csdef Register
ADR_TXDATA  = 0x48
ADR_RXDATA  = 0x4C

# FSM-States
S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_DONE = 0, 1, 2, 3, 4

# Hardcoded Test Data (DEADBEEF)
PAGE_PROGRAM_DATA = [
    0xDE,  # Byte 0
    0xAD,  # Byte 1
    0xBE,  # Byte 2
    0xEF,  # Byte 3
]


def build_wb_master_pp():
    """
    PAGE_PROGRAM Wishbone Master für hardcoded DEADBEEF (4 Bytes)
    
    Inputs:
    - start: Start-Signal
    - clkdiv: SPI Clock Divider
    - write_addr: 24-bit Programmier-Adresse
    
    Outputs:
    - done, ok, busy: Status-Signale
    """
    
    # ---------- I/O ----------
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    write_addr = pl.Input(24, 'write_addr')   # 24-bit Adresse

    done       = pl.Output(1, 'wbm_done')
    ok         = pl.Output(1, 'wbm_ok')
    busy       = pl.Output(1, 'wbm_busy')

    # Wishbone Master Interface
    wb_addr_o  = pl.WireVector(32, 'wb_addr_o')
    wb_data_o  = pl.WireVector(32, 'wb_data_o')
    wb_we_o    = pl.WireVector(1,  'wb_we_o')
    wb_stb_o   = pl.WireVector(1,  'wb_stb_o')
    wb_data_i  = pl.WireVector(32, 'wb_data_i')
    wb_ack_i   = pl.WireVector(1,  'wb_ack_i')

    # ---------- Register ----------
    r_adr      = pl.Register(32, 'r_adr');   wb_addr_o <<= r_adr
    r_wdat     = pl.Register(32, 'r_wdat');  wb_data_o <<= r_wdat
    r_we       = pl.Register(1,  'r_we');    wb_we_o   <<= r_we
    r_stb      = pl.Register(1,  'r_stb');   wb_stb_o  <<= r_stb

    r_done     = pl.Register(1, 'r_done'); done <<= r_done
    r_ok       = pl.Register(1, 'r_ok');   ok   <<= r_ok
    r_busy     = pl.Register(1, 'r_busy'); busy <<= r_busy

    start_q    = pl.Register(1, 'r_start_q'); start_q.next <<= start
    start_edge = start & ~start_q

    r_rdword   = pl.Register(32, 'r_rdword')
    step       = pl.Register(8,  'r_step')
    state      = pl.Register(3,  'r_state')

    # Adresse in Bytes aufteilen
    addr_byte2 = write_addr[16:24]  # A23-A16
    addr_byte1 = write_addr[8:16]   # A15-A8
    addr_byte0 = write_addr[0:8]    # A7-A0

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Transaction-Signale
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    # ---------- Step-Definition ----------
    with pl.conditional_assignment:
        # SETUP 0..3 (wie immer)
        with step == 0:
            t_addr   |= ADR_SCKDIV;   t_wdat |= clkdiv_zext32; t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr   |= ADR_SCKMODE;  t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr   |= ADR_FMT;      t_wdat |= 0x00080000; t_we |= 1; t_issue |= 1  # SPI Mode
        with step == 3:
            t_addr   |= ADR_RXDATA;   t_we   |= 0; t_issue |= 1; t_capture |= 1  # RX Flush

        # TX: WREN + PP + Adresse + Daten (alles ins FIFO) (steps 4-12)
        # Ein einziger Frame! CS bleibt während ALLEM low!
        with step == 4:
            t_addr |= ADR_TXDATA; t_wdat |= 0x06;        t_we |= 1; t_issue |= 1  # WREN ins FIFO
        with step == 5:
            t_addr |= ADR_TXDATA; t_wdat |= 0x02;        t_we |= 1; t_issue |= 1  # PP cmd ins FIFO
        with step == 6:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte2;  t_we |= 1; t_issue |= 1  # A23-A16 ins FIFO
        with step == 7:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte1;  t_we |= 1; t_issue |= 1  # A15-A8 ins FIFO
        with step == 8:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte0;  t_we |= 1; t_issue |= 1  # A7-A0 ins FIFO
        with step == 9:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[0]; t_we |= 1; t_issue |= 1  # 0xDE
        with step == 10:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[1]; t_we |= 1; t_issue |= 1  # 0xAD
        with step == 11:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[2]; t_we |= 1; t_issue |= 1  # 0xBE
        with step == 12:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[3]; t_we |= 1; t_issue |= 1  # 0xEF
        
        # EIN Frame für alles: CS low, warte auf Übertragung, CS high (steps 13-23)
        with step == 13:
            t_addr |= ADR_CS;     t_wdat |= 0;           t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-FIFO Polling (steps 14-22) - Warte auf 9 RX-Bytes (1 WREN + 1 PP + 3 addr + 4 data)
        with (step >= 14) & (step < 23):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 23:
            t_addr |= ADR_CS;     t_wdat |= 1;           t_we |= 1; t_issue |= 1  # CS high (csdef=1)

        # WIP-Polling: RDSR1 (0x05) Loop (steps 29-58)
        with step == 29:
            t_addr |= ADR_TXDATA; t_wdat |= 0x05; t_we |= 1; t_issue |= 1  # RDSR1 cmd
        with step == 30:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy für SR1
        with step == 31:
            t_addr |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # Poll RX (steps 32-57)
        with (step >= 32) & (step < 57):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 58:
            t_addr |= ADR_CS;     t_wdat |= 1;    t_we |= 1; t_issue |= 1  # CS high (csdef=1) → restart poll

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    data8 = r_rdword[0:8]
    wip_bit = r_rdword[0]  # WIP = Bit 0 von SR1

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
            r_done.next |= r_done; r_ok.next |= r_ok; r_busy.next |= r_busy
            step.next   |= step
            r_rdword.next |= r_rdword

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
            r_done.next |= r_done; r_ok.next   |= r_ok;   r_busy.next |= r_busy
            step.next   |= step

        # POSTACK
        # RX Flush (step 3)
        with (state == S_POSTACK) & (step == 3):
            state.next |= S_ISSUE
            with empty:   step.next |= 4
            with ~empty:  step.next |= 3

        # RX-Polling nach CS low (steps 14-22) - warten bis 9 Bytes empfangen
        with (state == S_POSTACK) & (step >= 14) & (step < 23) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        with (state == S_POSTACK) & (step >= 14) & (step < 23) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1  # Nächster Poll-Step

        # WIP-Polling (steps 32-57)
        with (state == S_POSTACK) & (step >= 32) & (step < 57) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        # WIP noch gesetzt → restart poll
        with (state == S_POSTACK) & (step >= 32) & (step < 57) & ~empty & wip_bit:
            state.next |= S_ISSUE
            step.next  |= 29  # Zurück zu RDSR1 start

        # WIP clear → CS high und fertig
        with (state == S_POSTACK) & (step >= 32) & (step < 57) & ~empty & ~wip_bit:
            state.next |= S_ISSUE
            step.next  |= 58

        # CS high nach WIP-Poll → DONE
        with (state == S_POSTACK) & (step == 58):
            state.next |= S_DONE
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Normale Steps (0-2, 4-31)
        with (state == S_POSTACK) & (((step >= 0) & (step < 3)) | 
                                     ((step >= 4) & (step <= 31))):
            state.next |= S_ISSUE
            step.next  |= step + 1

        # DONE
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
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }