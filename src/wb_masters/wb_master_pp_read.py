# wb_master_pp_read.py
# Kombinierter PAGE_PROGRAM + READ Wishbone Master
# Schreibt 4 Bytes mit PP, dann liest sie sofort zurück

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


def build_wb_master_pp_read():
    """
    Kombinierter PAGE_PROGRAM + READ Master (hardcoded DEADBEEF)
    
    Inputs:
    - start, clkdiv
    - write_addr: Adresse zum Schreiben UND Lesen
    
    Outputs:
    - done, ok, busy
    - read_data0-3: Die 4 zurückgelesenen Bytes
    """
    
    # ---------- I/O ----------
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    write_addr = pl.Input(24, 'write_addr')

    done       = pl.Output(1, 'wbm_done')
    ok         = pl.Output(1, 'wbm_ok')
    busy       = pl.Output(1, 'wbm_busy')
    
    read_data0 = pl.Output(8, 'read_data0')
    read_data1 = pl.Output(8, 'read_data1')
    read_data2 = pl.Output(8, 'read_data2')
    read_data3 = pl.Output(8, 'read_data3')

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

    r_data0 = pl.Register(8, 'r_data0'); read_data0 <<= r_data0
    r_data1 = pl.Register(8, 'r_data1'); read_data1 <<= r_data1
    r_data2 = pl.Register(8, 'r_data2'); read_data2 <<= r_data2
    r_data3 = pl.Register(8, 'r_data3'); read_data3 <<= r_data3

    start_q    = pl.Register(1, 'r_start_q'); start_q.next <<= start
    start_edge = start & ~start_q

    r_rdword   = pl.Register(32, 'r_rdword')
    step       = pl.Register(8,  'r_step')
    state      = pl.Register(3,  'r_state')
    rx_cnt     = pl.Register(4,  'r_rx_cnt')

    # Adresse in Bytes aufteilen
    addr_byte2 = write_addr[16:24]
    addr_byte1 = write_addr[8:16]
    addr_byte0 = write_addr[0:8]

    clkdiv_zext32 = pl.concat(pl.Const(0, bitwidth=16), clkdiv)

    # Transaction-Signale
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    t_capture = pl.WireVector(1,  't_capture')

    # ---------- Step-Definition ----------
    # PHASE 1: PAGE_PROGRAM (steps 0-33)
    # PHASE 2: READ (steps 39-73)
    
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

        # ========== PAGE_PROGRAM: TX WREN + PP + Addr + Data (steps 4-12) ==========
        with step == 4:
            t_addr |= ADR_TXDATA; t_wdat |= 0x06;        t_we |= 1; t_issue |= 1  # WREN
        with step == 5:
            t_addr |= ADR_TXDATA; t_wdat |= 0x02;        t_we |= 1; t_issue |= 1  # PP cmd
        with step == 6:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte2;  t_we |= 1; t_issue |= 1  # A23-A16
        with step == 7:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte1;  t_we |= 1; t_issue |= 1  # A15-A8
        with step == 8:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte0;  t_we |= 1; t_issue |= 1  # A7-A0
        with step == 9:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[0]; t_we |= 1; t_issue |= 1  # 0xDE
        with step == 10:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[1]; t_we |= 1; t_issue |= 1  # 0xAD
        with step == 11:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[2]; t_we |= 1; t_issue |= 1  # 0xBE
        with step == 12:
            t_addr |= ADR_TXDATA; t_wdat |= PAGE_PROGRAM_DATA[3]; t_we |= 1; t_issue |= 1  # 0xEF
        
        # ========== PP: CS low + RX Poll + CS high (steps 13-23) ==========
        with step == 13:
            t_addr |= ADR_CS;     t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-FIFO Polling (14-22) - Warte auf 9 Bytes
        with (step >= 14) & (step < 23):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 23:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1)

        # ========== WIP-Polling: RDSR1 Loop (steps 29-34) ==========
        with step == 29:
            t_addr |= ADR_TXDATA; t_wdat |= 0x05; t_we |= 1; t_issue |= 1  # RDSR1 cmd
        with step == 30:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy
        with step == 31:
            t_addr |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # Poll RX (32-33)
        with (step >= 32) & (step < 34):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 34:
            t_addr |= ADR_CS;     t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1)

        # ========== READ: TX READ + Addr + Dummies (steps 39-47) ==========
        with step == 39:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        
        with step == 40:
            t_addr |= ADR_TXDATA; t_wdat |= 0x03;        t_we |= 1; t_issue |= 1  # READ cmd
        with step == 41:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte2;  t_we |= 1; t_issue |= 1  # A23-A16
        with step == 42:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte1;  t_we |= 1; t_issue |= 1  # A15-A8
        with step == 43:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte0;  t_we |= 1; t_issue |= 1  # A7-A0
        with step == 44:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 0
        with step == 45:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 1
        with step == 46:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 2
        with step == 47:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy 3
        
        # ========== READ: CS low + RX Poll + CS high (steps 48-73) ==========
        with step == 48:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-FIFO Polling (49-72) - Warte auf 8 Bytes (4 Echo + 4 Data)
        with (step >= 49) & (step < 73):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 73:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → DONE

        with pl.otherwise:
            t_addr   |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0

    # ---------- FSM ----------
    empty = r_rdword[31]
    data8 = r_rdword[0:8]
    wip_bit = r_rdword[0]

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
            r_rdword.next |= 0
            r_data0.next |= 0; r_data1.next |= 0
            r_data2.next |= 0; r_data3.next |= 0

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
            r_rdword.next |= r_rdword
            r_data0.next |= r_data0; r_data1.next |= r_data1
            r_data2.next |= r_data2; r_data3.next |= r_data3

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
            r_data0.next |= r_data0; r_data1.next |= r_data1
            r_data2.next |= r_data2; r_data3.next |= r_data3

        # ========== POSTACK ==========
        
        # RX Flush (step 3 + 39)
        with (state == S_POSTACK) & ((step == 3) | (step == 39)):
            state.next |= S_ISSUE
            with empty:   step.next |= step + 1
            with ~empty:  step.next |= step  # nochmal

        # PP RX-Polling (14-22) - warten bis 9 Bytes empfangen
        with (state == S_POSTACK) & (step >= 14) & (step < 23) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        with (state == S_POSTACK) & (step >= 14) & (step < 23) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # WIP-Polling (32-33)
        with (state == S_POSTACK) & (step >= 32) & (step < 34) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        with (state == S_POSTACK) & (step >= 32) & (step < 34) & ~empty & wip_bit:
            state.next |= S_ISSUE
            step.next  |= 29  # Restart poll
        with (state == S_POSTACK) & (step >= 32) & (step < 34) & ~empty & ~wip_bit:
            state.next |= S_ISSUE
            step.next  |= 34

        # CS high nach WIP → Spring zu READ (step 34)
        with (state == S_POSTACK) & (step == 34):
            state.next |= S_ISSUE
            step.next  |= 39

        # READ RX-Polling (49-72) - Echo-Bytes verwerfen (rx_cnt 0-3), dann Data sammeln (4-7)
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & empty:
            state.next |= S_ISSUE
            step.next  |= step
        
        # Echo verwerfen (rx_cnt 0-3)
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & ~empty & (rx_cnt < 4):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= rx_cnt + 1
        
        # Data sammeln
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & ~empty & (rx_cnt == 4):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= 5
            r_data0.next |= data8
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & ~empty & (rx_cnt == 5):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= 6
            r_data1.next |= data8
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & ~empty & (rx_cnt == 6):
            state.next |= S_ISSUE
            step.next  |= step + 1
            rx_cnt.next |= 7
            r_data2.next |= data8
        with (state == S_POSTACK) & (step >= 49) & (step < 73) & ~empty & (rx_cnt == 7):
            state.next |= S_ISSUE
            step.next  |= 73  # Jump to CS high
            rx_cnt.next |= 8
            r_data3.next |= data8

        # CS high nach READ → DONE (step 73)
        with (state == S_POSTACK) & (step == 73):
            state.next |= S_DONE
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Normal steps (0-2, 4-31, 40-48)
        with (state == S_POSTACK) & (((step >= 0) & (step < 3)) |
                                     ((step >= 4) & (step <= 31)) |
                                     ((step >= 40) & (step <= 48))):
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
        'read_data0': read_data0, 'read_data1': read_data1,
        'read_data2': read_data2, 'read_data3': read_data3,
        'done': done, 'ok': ok, 'busy': busy,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }