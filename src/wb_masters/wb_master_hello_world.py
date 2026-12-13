# wb_master_hello_world.py
# PAGE_PROGRAM (0x02) Wishbone Master für "Hello World\n" (12 Bytes)
# Hardcoded data for "Hello World\n"
# FU740-compatible version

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

# "Hello World\n" als 12 Bytes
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


def build_wb_master_hello_world():
    """
    PAGE_PROGRAM Wishbone Master für "Hello World\n" (12 Bytes)
    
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
    write_addr = pl.Input(24, 'write_addr')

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
        # SETUP 0..2 (setup ohne EN)
        with step == 0:
            t_addr   |= ADR_SCKDIV;   t_wdat |= clkdiv_zext32; t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr   |= ADR_SCKMODE;  t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr   |= ADR_FMT;      t_wdat |= 0x00080000; t_we |= 1; t_issue |= 1  # SPI Mode
        with step == 3:
            t_addr   |= ADR_RXDATA;   t_we   |= 0; t_issue |= 1; t_capture |= 1  # RX Flush

        # TX: WREN + PP + Adresse + Daten (alles ins FIFO) (steps 4-20)
        with step == 4:
            t_addr |= ADR_TXDATA; t_wdat |= 0x06;         t_we |= 1; t_issue |= 1  # WREN
        with step == 5:
            t_addr |= ADR_TXDATA; t_wdat |= 0x02;         t_we |= 1; t_issue |= 1  # PP cmd
        with step == 6:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte2;   t_we |= 1; t_issue |= 1  # A23-A16
        with step == 7:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte1;   t_we |= 1; t_issue |= 1  # A15-A8
        with step == 8:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte0;   t_we |= 1; t_issue |= 1  # A7-A0
        
        # 12 Data Bytes ins FIFO (steps 9-20) - "Hello World\n"
        with step == 9:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[0];  t_we |= 1; t_issue |= 1  # 'H'
        with step == 10:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[1];  t_we |= 1; t_issue |= 1  # 'e'
        with step == 11:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[2];  t_we |= 1; t_issue |= 1  # 'l'
        with step == 12:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[3];  t_we |= 1; t_issue |= 1  # 'l'
        with step == 13:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[4];  t_we |= 1; t_issue |= 1  # 'o'
        with step == 14:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[5];  t_we |= 1; t_issue |= 1  # ' '
        with step == 15:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[6];  t_we |= 1; t_issue |= 1  # 'W'
        with step == 16:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[7];  t_we |= 1; t_issue |= 1  # 'o'
        with step == 17:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[8];  t_we |= 1; t_issue |= 1  # 'r'
        with step == 18:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[9];  t_we |= 1; t_issue |= 1  # 'l'
        with step == 19:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[10]; t_we |= 1; t_issue |= 1  # 'd'
        with step == 20:
            t_addr |= ADR_TXDATA; t_wdat |= HELLO_WORLD_DATA[11]; t_we |= 1; t_issue |= 1  # '\n'
        
        # EIN Frame für alles: CS low, warte auf Übertragung, CS high (steps 21-39)
        with step == 21:
            t_addr |= ADR_CS;     t_wdat |= 0;            t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-FIFO Polling (steps 22-38) - warte auf 17 Bytes (1 WREN + 1 PP + 3 addr + 12 data)
        with (step >= 22) & (step < 39):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 39:
            t_addr |= ADR_CS;     t_wdat |= 1;            t_we |= 1; t_issue |= 1  # CS high (csdef=1)

        # WIP-Polling: RDSR1 (0x05) Loop (steps 49-78)
        with step == 49:
            t_addr |= ADR_TXDATA; t_wdat |= 0x05; t_we |= 1; t_issue |= 1  # RDSR1 cmd
        with step == 50:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy
        with step == 51:
            t_addr |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # Poll RX (steps 52-77)
        with (step >= 52) & (step < 78):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 78:
            t_addr |= ADR_CS;     t_wdat |= 1;    t_we |= 1; t_issue |= 1  # CS high (csdef=1) → restart poll

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    wip_bit = r_rdword[0]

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

        # RX-Polling nach CS low (steps 22-38) - warten bis 17 Bytes empfangen
        with (state == S_POSTACK) & (step >= 22) & (step < 39) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        with (state == S_POSTACK) & (step >= 22) & (step < 39) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1  # Nächster Poll-Step

        # WIP-Polling (steps 52-77)
        with (state == S_POSTACK) & (step >= 52) & (step < 78) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        # WIP noch gesetzt → restart poll
        with (state == S_POSTACK) & (step >= 52) & (step < 78) & ~empty & wip_bit:
            state.next |= S_ISSUE
            step.next  |= 49  # Zurück zu RDSR1 start

        # WIP clear → CS high und fertig
        with (state == S_POSTACK) & (step >= 52) & (step < 78) & ~empty & ~wip_bit:
            state.next |= S_ISSUE
            step.next  |= 78

        # CS high nach WIP-Poll → DONE
        with (state == S_POSTACK) & (step == 78):
            state.next |= S_DONE
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Normale Steps (0-2, 4-51)
        with (state == S_POSTACK) & (((step >= 0) & (step < 3)) | 
                                     ((step >= 4) & (step <= 51))):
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