import pyrtl as pl

sll = pl.shift_left_logical
srl = pl.shift_right_logical

# ---- Kommandos (nur die relevanten hier) ----
RDID    = 0x9F
RDSR1   = 0x05
WRDI    = 0x04
WREN    = 0x06
WRAR    = 0x71
QPIEN   = 0x38
QPIEX   = 0xF5
CLSR    = 0x30
PP      = 0x02
READ    = 0x03
SE      = 0x20
HBE     = 0x52
BE      = 0xD8
CE      = 0x60
QIOR    = 0xEB

# ---- Modell ----
def s25fl256l(cs, sclk, inp, name="0"):
    """
    SPI-Flash-Modell:
      - Single (1-1-1) & QPI (4-4-4)
      - Eingaben auf steigender Flanke von sclk
      - Ausgaben auf fallender Flanke von sclk
      - Dummy-Zyklen für QIOR per SBL (1 Byte) konfigurierbar (Default 8)
    Zeiten                                              typ  max
     - PP  Page programming (256 bytes)                 300 1200 us
     - BP1 Byte programming (first byte)                 50   60 us
     - BP2 Additional byte programming (after first byte) 6   20 us
     - SE  Sector erase time      (4KB)                  50  250 ms
     - HBE Half block erase time (32KB)                 190  363 ms
     - BE Block erase time       (64KB)                 270  725 ms
     - CE Chip erase time (S25FL256L)                   140  360  s 

    """

    # ---------- Grund-Setup ----------
    sclk_prev        = pl.Register(1, f'sclk_prev_{name}')
    sclk_prev.next <<= sclk
    rising           = ~sclk_prev & sclk
    falling          =  sclk_prev & ~sclk

    # Zustände
    ST_CMD   = 0
    ST_ADDR  = 1
    ST_DUMMY = 2
    ST_READ  = 3
    ST_WR    = 4
    ST_MODE  = 5

    state    = pl.Register(3, f'state_{name}')

    # Status und Configuration Register
    sr1v     = pl.Register(8, f'sr1v_{name}')                     # Status 1        (for WIP, WEL)
    sr2v     = pl.Register(8, f'sr2v_{name}')                     # Status 2        (for P_ERR, E_ERR)
    cr2v     = pl.Register(8, f'cr2v_{name}')                     # Configuration 2 (for QPI)
    #cr3v     = pl.Register(8, f'cr3v_{name}', reset_value = 0x08) # Configuration 3 (for Read Latency)
    # Read Latency : MHz (QIOR im QPI Modus)
    read_latency = {0 : 108, 1 :  35, 2 :  45,  3 :  55,  4 :  65,  5 :  75,  6 :  85,  7 :  95,
                    8 : 108, 9 : 115, 10 : 115, 11 : 120, 12 : 120, 13 : 133, 14 : 133, 15 : 133}

   # Bits
    wel      = pl.WireVector(1, f'wel_{name}')         
    wip      = pl.WireVector(1, f'wip_{name}')
    qpi      = pl.WireVector(1, f'qpi_{name}')
    wip    <<= sr1v[0]
    wel    <<= sr1v[1]
    qpi    <<= cr2v[3] 


    # Instruction 
    insn     = pl.WireVector(8, f'insn_{name}')
    instr    = pl.Register(8,  f'instr_{name}')

    addr     = pl.Register(24, f'addr_{name}')
    #dummy    = pl.Register(6,  f'dummy_left_{name}')

    data     = pl.WireVector(8, f'data_{name}')
    data_reg = pl.Register(8,  f'data_reg_{name}')

    mode     = pl.Register(1, f'mode_{name}')
    
    o        = pl.WireVector(4, f'o_{name}')

    # Speicher (für Simulation reicht 64KB -> addrwidth=16)
    AW          = 16
    mem         = pl.MemBlock(bitwidth=8, addrwidth=AW, max_read_ports=3, name=f'mem_{name}')

    jedec_id    = pl.Const(0x016019, bitwidth=24)         # JEDEC-ID (24 Bit): 0x01 0x60 0x19
    bitpos      = pl.Register(5, f'bitpos_{name}')        # 0..23
    
    wip_reg     = pl.Register(5, f'wip_reg_{name}')
    WIP_CYCLES  = 20

    # ---------- Eingaben auf steigender Flanke ----------
    with pl.conditional_assignment: #(defaults={instr_bits:0}):
        with rising & (cs == 0):
            with state == ST_CMD:
                with qpi == 0:      
                    insn                  |= sll(instr, 1) | inp[0]
                    instr.next            |= insn
                    with bitpos == 7:
                        bitpos.next       |= 0
                        with (insn == RDID) | (insn == RDSR1):
                            state.next    |= ST_READ
                        with insn == WREN:
                            sr1v.next     |= sr1v | 0x02 # WEL (Bit 1) setzen
                            state.next    |= ST_CMD
                        with insn == WRDI:
                            sr1v.next     |= sr1v & 0xFD # WEL (Bit 1) löschen
                            state.next    |= ST_CMD
                        with insn == QPIEN:
                            cr2v.next     |= cr2v | 0x08 # QPI (Bit 3) setzen
                            state.next    |= ST_CMD 
                        with insn == CLSR:
                            sr1v.next     |= sr1v & 0xFC # WIP, WEL     (Bit 0,1) löschen
                            sr2v.next     |= sr2v & 0x9F # E_ERR, P_ERR (Bit 5,6) löschen
                            state.next    |= ST_CMD  
                        with (insn == PP)  | (insn == READ) | (insn == SE) | \
                             (insn == HBE) | (insn == BE)   | (insn == CE):
                            state.next    |= ST_ADDR      
                        with pl.otherwise:
                            state.next    |= ST_CMD   
                    with pl.otherwise:
                        bitpos.next       |= bitpos + 1    
                with qpi == 1:    
                    insn                  |= sll(instr, 4) | inp
                    instr.next            |= insn
                    with bitpos == 4:
                        bitpos.next       |= 0
                        with (insn == RDID) | (insn == RDSR1):
                            state.next    |= ST_READ
                        with insn == WREN:
                            sr1v.next     |= sr1v | 0x02 # WEL (Bit 1) setzen
                            state.next    |= ST_CMD    
                        with insn == WRDI:
                            sr1v.next     |= sr1v & 0xFD # WEL (Bit 1) löschen
                            state.next    |= ST_CMD    
                        with insn == QPIEX:
                            cr2v.next     |= cr2v & 0xF7 # QPI (Bit 3) löschen
                            state.next    |= ST_CMD 
                        with insn == CLSR:
                            sr1v.next     |= sr1v & 0xFC # WIP, WEL     (Bit 0,1) löschen
                            sr2v.next     |= sr2v & 0x9F # E_ERR, P_ERR (Bit 5,6) löschen
                            state.next    |= ST_CMD  
                        with (insn == PP)  | (insn == READ) | (insn == SE) | \
                             (insn == HBE) | (insn == BE)   | (insn == CE) | (insn == QIOR):
                            state.next    |= ST_ADDR       
                        with pl.otherwise:
                            state.next    |= ST_READ       
                    with pl.otherwise:
                        bitpos.next       |= bitpos + 4    
            with state == ST_ADDR:
                with qpi == 0: 
                    addr.next               |= sll(addr, 1) | inp[0]
                    with bitpos == 23:
                        bitpos.next       |= 0
                        with instr == PP:
                            state.next    |= ST_WR
                        with instr == READ:
                            state.next    |= ST_READ  
                        with instr == SE:
                            state.next    |= ST_CMD  
                        with instr == QIOR:
                            state.next    |= ST_MODE      
                    with pl.otherwise:   
                        bitpos.next       |= bitpos + 1 
                with qpi == 1: 
                    addr.next              |= sll(addr, 4) | inp
                    with bitpos == 20:
                        bitpos.next       |= 0
                        with instr == PP:
                            state.next    |= ST_WR
                        with (instr == READ):
                            state.next    |= ST_READ  
                        with instr == SE:
                            state.next    |= ST_CMD    
                        with instr == QIOR:
                            state.next    |= ST_MODE         
                    with pl.otherwise:  
                        bitpos.next       |= bitpos + 4   

            with state == ST_WR:
                with (qpi == 0) & (wel == 1):
                    data                  |= sll(data_reg, 1) | inp[0]
                    with bitpos == 7:
                        bitpos.next       |= 0
                        mem[addr[:AW]]    |= data & mem[addr[:AW]]  # Note: set bits to zero 
                        addr.next         |= addr + 1
                        sr1v.next         |= sr1v | 0x1 # WIP setzen
                        wip_reg.next      |= WIP_CYCLES
                        state.next        |= ST_WR
                    with pl.otherwise:
                        data_reg.next     |= data 
                        bitpos.next       |= bitpos + 1    
                with (qpi == 1) & (wel == 1):
                    data                  |= sll(data_reg, 4) | inp
                    with bitpos == 4:
                        bitpos.next       |= 0
                        mem[addr[:AW]]    |= data & mem[addr[:AW]]
                        addr.next         |= addr + 1
                        sr1v.next         |= sr1v | 0x1 # WIP setzen
                        wip_reg.next      |= WIP_CYCLES
                        state.next        |= ST_WR
                    with pl.otherwise:
                        data_reg.next     |= data
                        bitpos.next       |= bitpos + 4   

            with state == ST_MODE:
                # with (qpi == 0) & (wel == 1):
                #     data                  |= sll(data_reg, 1) | inp[0]
                #     with bitpos == 7:
                #         bitpos.next       |= 0
                #         mem[addr[:AW]]    |= data & mem[addr[:AW]]  # Note: set bits to zero 
                #         addr.next         |= addr + 1
                #         sr1v.next         |= sr1v | 0x1 # WIP setzen
                #         wip_reg.next      |= WIP_CYCLES
                #         state.next        |= ST_WR
                #     with pl.otherwise:
                #         data_reg.next     |= data 
                #         bitpos.next       |= bitpos + 1    
                with (qpi == 1):
                    data                  |= sll(data_reg, 4) | inp
                    data_reg.next         |= data
                    with bitpos == 4:
                        bitpos.next       |= 0
                        with data[4:8] == 0xA:
                            mode.next     |= 1
                        with pl.otherwise:
                            mode.next     |= 0    
                        state.next        |= ST_DUMMY    
                    with pl.otherwise:
                        bitpos.next       |= bitpos + 4  

            with state == ST_DUMMY:
                with (qpi == 1):
                    with bitpos == 7: #cr3v[0:4]:
                        bitpos.next       |= 0 
                        state.next        |= ST_READ    
                    with pl.otherwise:
                        bitpos.next       |= bitpos + 1 

    # ---------- Ausgaben auf fallender Flanke ----------
        with falling & (cs == 0):
            with (state == ST_READ) & (instr == RDID):
                with qpi == 0:        
                    o                   |= srl(jedec_id, (23 - bitpos)) & 1 
                    bitpos.next         |= bitpos + 1
                    with bitpos == 23:
                        state.next      |= ST_CMD
                with qpi == 1:
                    o                   |= srl(jedec_id, (20 - bitpos)) & 0xF
                    bitpos.next         |= bitpos + 4
                    with bitpos == 20:
                        state.next      |= ST_CMD
            with (state == ST_READ) & (instr == RDSR1):
                with qpi == 0:        
                    o                   |= srl(sr1v, (7 - bitpos)) & 1 
                    bitpos.next         |= bitpos + 1
                    with bitpos == 7:
                        state.next      |= ST_CMD
                with qpi == 1:
                    o                   |= srl(sr1v, (4 - bitpos)) & 0xF
                    bitpos.next         |= bitpos + 4
                    with bitpos == 4:
                        state.next      |= ST_CMD  
            with (state == ST_READ):
                data                    |= mem[addr[:AW]]
                with (instr == READ) & (qpi == 0):  
                    o                   |= srl(data, (7 - bitpos)) & 1
                    with bitpos == 7:
                        addr.next       |= addr + 1
                        bitpos.next     |= 0
                    with pl.otherwise:
                        bitpos.next     |= bitpos + 1    
               
                with (instr == QIOR) & (qpi == 1):
                    o                   |= srl(data, (4 - bitpos)) & 0xF
                    with bitpos == 4:
                        addr.next       |= addr + 1
                        bitpos.next     |= 0
                    with pl.otherwise:
                        bitpos.next     |= bitpos + 4        

    # ---------- CS# High: Transaktionsende / Reset leichter Zähler ----------
        with cs == 1:
            state.next         |= ST_CMD
            bitpos.next        |= 0
            o                  |= 0  
            addr.next          |= 0
            data_reg.next      |= 0
            with instr != WREN:
                sr1v.next      |= sr1v & 0xFD     # WEL löschen   
            with (instr == SE) | (insn == HBE) | (insn == BE)   | (insn == CE):  
                sr1v.next      |= sr1v | 0x1      # WIP setzen
                wip_reg.next   |= WIP_CYCLES   
        with wip_reg > 0:                         # Simulation der Schreibdauer
            wip_reg.next       |= wip_reg - 1
        with wip_reg == 0:
            sr1v.next          |= sr1v & 0xFE      # WIP löschen        

    return o
