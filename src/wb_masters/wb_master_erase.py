# wb_master_erase.py
# Simple SECTOR_ERASE (0x20) Wishbone Master
# Analog zu test_se() aus spi_testbench.py

import pyrtl as pl

# Wishbone Adressen
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40
ADR_EN      = 0x14
ADR_CS      = 0x0C
ADR_TXDATA  = 0x48

S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_DONE = 0, 1, 2, 3, 4


def build_wb_master_erase():
    """Simple ERASE Master - nur WREN + ERASE Command, fertig!"""
    
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    write_addr = pl.Input(24, 'write_addr')
    
    done       = pl.Output(1, 'wbm_done')
    ok         = pl.Output(1, 'wbm_ok')
    
    wb_addr_o  = pl.WireVector(32, 'wb_addr_o')
    wb_data_o  = pl.WireVector(32, 'wb_data_o')
    wb_we_o    = pl.WireVector(1,  'wb_we_o')
    wb_stb_o   = pl.WireVector(1,  'wb_stb_o')
    wb_data_i  = pl.WireVector(32, 'wb_data_i')
    wb_ack_i   = pl.WireVector(1,  'wb_ack_i')
    
    r_adr      = pl.Register(32, 'r_adr');   wb_addr_o <<= r_adr
    r_wdat     = pl.Register(32, 'r_wdat');  wb_data_o <<= r_wdat
    r_we       = pl.Register(1,  'r_we');    wb_we_o   <<= r_we
    r_stb      = pl.Register(1,  'r_stb');   wb_stb_o  <<= r_stb
    r_done     = pl.Register(1, 'r_done');   done <<= r_done
    r_ok       = pl.Register(1, 'r_ok');     ok   <<= r_ok
    
    start_q    = pl.Register(1, 'r_start_q'); start_q.next <<= start
    start_edge = start & ~start_q
    
    step       = pl.Register(8,  'r_step')
    state      = pl.Register(3,  'r_state')
    
    addr_byte2 = write_addr[16:24]
    addr_byte1 = write_addr[8:16]
    addr_byte0 = write_addr[0:8]
    clkdiv_z = pl.concat(pl.Const(0, 16), clkdiv)
    
    t_addr    = pl.WireVector(32, 't_addr')
    t_wdat    = pl.WireVector(32, 't_wdat')
    t_we      = pl.WireVector(1,  't_we')
    t_issue   = pl.WireVector(1,  't_issue')
    
    # Steps: Setup (0-3) â†’ WREN (4-6) â†’ ERASE (7-12) â†’ Done!
    with pl.conditional_assignment:
        with step == 0:
            t_addr |= ADR_SCKDIV; t_wdat |= clkdiv_z; t_we |= 1; t_issue |= 1
        with step == 1:
            t_addr |= ADR_SCKMODE; t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 2:
            t_addr |= ADR_FMT; t_wdat |= 0; t_we |= 1; t_issue |= 1
        with step == 3:
            t_addr |= ADR_EN; t_wdat |= 1; t_we |= 1; t_issue |= 1
        
        # WREN
        with step == 4:
            t_addr |= ADR_TXDATA; t_wdat |= 0x06; t_we |= 1; t_issue |= 1
        with step == 5:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low
        with step == 6:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high
        
        # ERASE
        with step == 7:
            t_addr |= ADR_TXDATA; t_wdat |= 0x20; t_we |= 1; t_issue |= 1  # SE cmd
        with step == 8:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte2; t_we |= 1; t_issue |= 1
        with step == 9:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte1; t_we |= 1; t_issue |= 1
        with step == 10:
            t_addr |= ADR_TXDATA; t_wdat |= addr_byte0; t_we |= 1; t_issue |= 1
        with step == 11:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low
        with step == 12:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high
            # â†’ Hier passiert Memory Patching (in wb_helpers)
        
        with pl.otherwise:
            t_addr |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0
    
    # FSM
    with pl.conditional_assignment:
        with state == S_IDLE:
            with start_edge:
                state.next |= S_ISSUE
            with ~start_edge:
                state.next |= S_IDLE
            r_done.next |= 0; r_ok.next |= 0
            r_stb.next |= 0; r_we.next |= 0
            step.next |= 0
        
        with state == S_ISSUE:
            with t_issue:
                state.next |= S_WAITACK
                r_adr.next |= t_addr
                r_wdat.next |= t_wdat
                r_we.next |= t_we
                r_stb.next |= 1
            with ~t_issue:
                state.next |= S_POSTACK
        
        with state == S_WAITACK:
            with wb_ack_i:
                state.next |= S_POSTACK
                r_stb.next |= 0
                r_we.next |= 0
            with ~wb_ack_i:
                state.next |= S_WAITACK
        
        with state == S_POSTACK:
            with step == 12:  # Nach CS high â†’ Done!
                state.next |= S_DONE
                r_done.next |= 1
                r_ok.next |= 1
            with step < 12:
                state.next |= S_ISSUE
                step.next |= step + 1
            with step > 12:
                state.next |= S_IDLE
        
        with state == S_DONE:
            with ~start:
                state.next |= S_IDLE
                r_done.next |= 0; r_ok.next |= 0
            with start:
                state.next |= S_DONE
    
    return {
        'start': start, 'clkdiv': clkdiv, 'write_addr': write_addr,
        'done': done, 'ok': ok,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }