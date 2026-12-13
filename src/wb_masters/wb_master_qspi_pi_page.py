# wb_master_qspi_pi_page.py
# QSPI FULL PAGE_PROGRAM für 256 Bytes Pi-Ziffern mit LOOP
# 
# Sequenz:
# 1. QPIEN (0x38) im SPI-Mode → aktiviert QSPI
# 2. WREN + PAGE_PROGRAM @ QSPI → schreibt 256 Bytes (mit Loop!)
# 3. WIP-Polling @ QSPI → wartet bis Flash fertig
#
# Pi-Ziffern als ASCII: "3,1,4,1,5,9,2,6,5,3,5,8,9,7,9,3,..." (256 Bytes)

import pyrtl as pl

# Wishbone-/SPI-Adressen
ADR_SCKDIV  = 0x00
ADR_SCKMODE = 0x04
ADR_FMT     = 0x40  # [0:1]=proto: 0=SPI, 2=QSPI
ADR_CS      = 0x14  # csdef Register
ADR_TXDATA  = 0x48
ADR_RXDATA  = 0x4C

# FSM-States
S_IDLE, S_ISSUE, S_WAITACK, S_POSTACK, S_LOOP, S_DONE = 0, 1, 2, 3, 4, 5

# Commands
CMD_QPIEN = 0x38  # Enter QPI Mode
CMD_WREN  = 0x06  # Write Enable
CMD_PP    = 0x02  # Page Program
CMD_RDSR1 = 0x05  # Read Status Register 1

# 256 Pi-Ziffern als ASCII mit Kommas
# "3,1,4,1,5,9,2,6,5,3,5,8,9,7,9,3,2,3,8,4,6,2,6,4,3,3,8,3,2,7,9,5,..."
PI_DIGITS_STR = "3141592653589793238462643383279502884197169399375105820974944592307816406286208998628034825342117067982148086513282306647093844609550582231725359408128481117450284102701938521105559644622948954930381964428810975665933446128475648233786783165271201909145648566923460348610454326648213393607260249141273"

PI_DATA = []
for i, digit in enumerate(PI_DIGITS_STR):
    if i > 0 and i < len(PI_DIGITS_STR):
        PI_DATA.append(ord(','))  # Komma
        if len(PI_DATA) >= 256:
            break
    PI_DATA.append(ord(digit))  # Ziffer als ASCII
    if len(PI_DATA) >= 256:
        break

# Auf genau 256 Bytes auffüllen (falls zu kurz)
while len(PI_DATA) < 256:
    PI_DATA.append(ord(' '))

# Auf genau 256 begrenzen
PI_DATA = PI_DATA[:256]

print(f"Pi-Data: {len(PI_DATA)} bytes")
print(f"First 50: {''.join(chr(b) for b in PI_DATA[:50])}")


def build_wb_master_qspi_pi_page():
    """
    QSPI FULL PAGE_PROGRAM Wishbone Master für 256 Bytes Pi-Ziffern
    
    Inputs:
    - start, clkdiv
    - write_addr: 24-bit Programmier-Adresse
    
    Outputs:
    - done, ok, busy
    - phase: 0=idle, 1=QPIEN done, 2=PP done, 3=WIP clear (done)
    - byte_cnt: aktueller Byte-Counter (Debug)
    """
    
    # ---------- I/O ----------
    start      = pl.Input(1,  'wbm_start')
    clkdiv     = pl.Input(16, 'wbm_clkdiv')
    write_addr = pl.Input(24, 'write_addr')

    done     = pl.Output(1, 'wbm_done')
    ok       = pl.Output(1, 'wbm_ok')
    busy     = pl.Output(1, 'wbm_busy')
    phase    = pl.Output(2, 'phase')
    byte_cnt = pl.Output(8, 'byte_cnt')  # Debug: aktueller Byte-Counter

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

    # Byte-Counter für Loop
    r_byte_cnt = pl.Register(8, 'r_byte_cnt')
    byte_cnt <<= r_byte_cnt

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

    # ---------- Pi-Data Lookup (konditionelle Zuweisung) ----------
    pi_byte_out = pl.WireVector(8, 'pi_byte_out')
    
    with pl.conditional_assignment:
        for i, byte_val in enumerate(PI_DATA):
            with r_byte_cnt == i:
                pi_byte_out |= byte_val
        with pl.otherwise:
            pi_byte_out |= 0x20  # Fallback: Space

    pi_byte_zext = pl.concat(pl.Const(0, bitwidth=24), pi_byte_out)

    # ---------- Step-Definition ----------
    # PHASE 0: Setup + QPIEN - Steps 0-8
    # PHASE 1: WREN + PP @ QSPI - Steps 9-30 + LOOP
    # PHASE 2: WIP-Polling @ QSPI - Steps 90-120
    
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

        # ========== RX Flush + QSPI Mode - Steps 9-10 ==========
        with step == 9:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        with step == 10:
            t_addr |= ADR_FMT;    t_wdat |= 0x00080002; t_we |= 1; t_issue |= 1  # QSPI Mode

        # ========== WREN + PAGE_PROGRAM @ QSPI - Steps 11-18 ==========
        # TX: WREN + PP + Addr (alles ins FIFO!)
        with step == 11:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_WREN; t_we |= 1; t_issue |= 1  # WREN
        with step == 12:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_PP;   t_we |= 1; t_issue |= 1  # PP
        with step == 13:
            t_addr |= ADR_TXDATA; t_wdat |= addr2_zext; t_we |= 1; t_issue |= 1  # A[23:16]
        with step == 14:
            t_addr |= ADR_TXDATA; t_wdat |= addr1_zext; t_we |= 1; t_issue |= 1  # A[15:8]
        with step == 15:
            t_addr |= ADR_TXDATA; t_wdat |= addr0_zext; t_we |= 1; t_issue |= 1  # A[7:0]
        
        # Step 16: Byte-Counter initialisieren
        with step == 16:
            t_addr |= 0; t_wdat |= 0; t_we |= 0; t_issue |= 0; t_capture |= 0
        
        # Step 17: TX Data Loop Marker (geht in S_LOOP State)
        with step == 17:
            t_addr |= ADR_TXDATA; t_wdat |= pi_byte_zext; t_we |= 1; t_issue |= 1
        
        # CS low + RX-Polling vorbereiten
        with step == 18:
            t_addr |= ADR_CS; t_wdat |= 0; t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # RX-Polling (19-80) - warte auf 261 Bytes @ QSPI (1 WREN + 1 PP + 3 addr + 256 data)
        with (step >= 19) & (step <= 80):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 81:
            t_addr |= ADR_CS; t_wdat |= 1; t_we |= 1; t_issue |= 1  # CS high (csdef=1) → phase=2

        # ========== WIP-Polling @ QSPI - Steps 90-120 ==========
        with step == 90:
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1  # RX Flush
        
        with step == 91:
            t_addr |= ADR_TXDATA; t_wdat |= CMD_RDSR1; t_we |= 1; t_issue |= 1  # RDSR1 cmd
        with step == 92:
            t_addr |= ADR_TXDATA; t_wdat |= 0x00; t_we |= 1; t_issue |= 1  # Dummy für SR1
        with step == 93:
            t_addr |= ADR_CS;     t_wdat |= 0;    t_we |= 1; t_issue |= 1  # CS low (csdef=0)
        
        # Poll RX (steps 94-118)
        with (step >= 94) & (step < 119):
            t_addr |= ADR_RXDATA; t_we |= 0; t_issue |= 1; t_capture |= 1
        
        with step == 119:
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
            r_byte_cnt.next |= 0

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
            r_byte_cnt.next |= r_byte_cnt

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
            r_byte_cnt.next |= r_byte_cnt

        # ========== POSTACK ==========
        
        # RX Flush (step 3, 9, 90)
        with (state == S_POSTACK) & ((step == 3) | (step == 9) | (step == 90)):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step+1, falsecase=step)

        # RX-Polling Loops
        # QPIEN (6-7)
        with (state == S_POSTACK) & (step >= 6) & (step < 8):
            state.next |= S_ISSUE
            step.next |= pl.select(empty, truecase=step, falsecase=step+1)

        # Byte-Counter Init (step 16)
        with (state == S_POSTACK) & (step == 16):
            state.next |= S_LOOP
            step.next  |= 17
            r_byte_cnt.next |= 0

        # PP RX-Polling (19-80) - warte auf 261 Bytes
        with (state == S_POSTACK) & (step >= 19) & (step <= 80) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        with (state == S_POSTACK) & (step >= 19) & (step <= 80) & ~empty:
            state.next |= S_ISSUE
            step.next  |= step + 1  # Nächster Poll-Step

        # WIP-Polling (94-118)
        with (state == S_POSTACK) & (step >= 94) & (step < 119) & empty:
            state.next |= S_ISSUE
            step.next  |= step  # Poll nochmal

        # WIP noch gesetzt → restart poll
        with (state == S_POSTACK) & (step >= 94) & (step < 119) & ~empty & wip_bit:
            state.next |= S_ISSUE
            step.next  |= 90  # Zurück zu RDSR1 start

        # WIP clear → CS high und fertig
        with (state == S_POSTACK) & (step >= 94) & (step < 119) & ~empty & ~wip_bit:
            state.next |= S_ISSUE
            step.next  |= 119

        # Phase Transitions
        with (state == S_POSTACK) & (step == 8):   # QPIEN done → PP
            state.next |= S_ISSUE
            step.next |= 9
            r_phase.next |= 1
        
        with (state == S_POSTACK) & (step == 81):  # PP done → WIP-Poll
            state.next |= S_ISSUE
            step.next |= 90
            r_phase.next |= 2
        
        with (state == S_POSTACK) & (step == 119):  # WIP clear → DONE
            state.next |= S_DONE
            r_phase.next |= 3
            r_busy.next |= 0; r_done.next |= 1; r_ok.next |= 1

        # Default: normale Steps
        with state == S_POSTACK:
            state.next |= S_ISSUE
            step.next  |= step + 1

        # ========== LOOP (TX Data Loop) ==========
        with state == S_LOOP:
            with wb_ack_i:
                # Byte wurde geschrieben
                with r_byte_cnt == 255:
                    # Alle 256 Bytes geschrieben → weiter zu CS low
                    state.next |= S_ISSUE
                    step.next  |= 18
                    r_byte_cnt.next |= 0
                with r_byte_cnt != 255:
                    # Nächstes Byte
                    state.next |= S_LOOP
                    step.next  |= 17
                    r_byte_cnt.next |= r_byte_cnt + 1
                r_stb.next  |= 0
                r_we.next   |= 0
            with ~wb_ack_i:
                # Warte auf ACK
                state.next |= S_LOOP
                # Transaction läuft bereits (von step 17)
                r_adr.next  |= ADR_TXDATA
                r_wdat.next |= pi_byte_zext
                r_we.next   |= 1
                r_stb.next  |= 1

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
        'phase': phase, 'byte_cnt': byte_cnt,
        'wb_addr_o': wb_addr_o, 'wb_data_o': wb_data_o,
        'wb_we_o': wb_we_o, 'wb_stb_o': wb_stb_o,
        'wb_data_i': wb_data_i, 'wb_ack_i': wb_ack_i,
    }


if __name__ == "__main__":
    print("\n=== Pi-Data Preview ===")
    print(f"Total bytes: {len(PI_DATA)}")
    print(f"First 100 chars: {''.join(chr(b) for b in PI_DATA[:100])}")
    print(f"Last 50 chars: {''.join(chr(b) for b in PI_DATA[-50:])}")