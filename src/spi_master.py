import pyrtl as pl
from pathlib import Path
import sys

# Projekt-Root zum Python-Path hinzufügen
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.fifo import fifo

def _edges(SCLK, CPOL, CPHA, name='spi'):
    prev    = pl.Register(1, f'prev_sclk_{name}')
    rising  = SCLK & ~prev
    falling = ~SCLK & prev
    prev.next <<= SCLK

    sample_edge = pl.WireVector(1, f'sample_edge_{name}')
    shift_edge  = pl.WireVector(1, f'shift_edge_{name}')
    with pl.conditional_assignment:
        with CPOL == 0:
            with CPHA == 0: sample_edge |= rising;  shift_edge |= falling
            with CPHA == 1: sample_edge |= falling; shift_edge |= rising
        with CPOL == 1:
            with CPHA == 0: sample_edge |= falling; shift_edge |= rising
            with CPHA == 1: sample_edge |= rising;  shift_edge |= falling
    return rising, falling, sample_edge, shift_edge


def spi_master_core(
    io_in,
    wb_addr, wb_data_i, wb_we, wb_stb,
    name='spi', depth_tx=32, depth_rx=32
):
    """
    SPI Master Core mit Wishbone-Interface (FU740 kompatibel)
    
    Wishbone Memory Map:
    
    === FU740 REGISTER ===
    0x00: sckdiv (R/W, 12-bit) - Clock Divider
    0x04: sckmode (R/W, 2-bit) - [1]=pol, [0]=pha
    0x10: csid (R/W, 32-bit) - Chip Select ID
    0x14: csdef (R/W, 1-bit) - Chip Select Default
    0x18: csmode (R/W, 2-bit) - Chip Select Mode
    0x28: delay0 (R/W, 32-bit) - cssck[7:0], sckcs[23:16]
    0x2C: delay1 (R/W, 32-bit) - intercs[7:0], interxfr[23:16]
    0x40: fmt (R/W, 32-bit) - proto[0:2], endian[2], dir[3], len[16:20]
    0x48: txdata (W: 8-bit, R: [31]=full)
    0x4C: rxdata (R: [7:0]=data, [31]=empty)
    0x50: txmark (R/W, 3-bit) - TX Watermark
    0x54: rxmark (R/W, 3-bit) - RX Watermark
    0x60: fctrl (R/W, 1-bit) - Flash Control Enable
    0x64: ffmt (R/W, 32-bit) - Flash Format (cmd_en, addr_len, pad_cnt, etc.)
    0x70: ie (R/W, 2-bit) - Interrupt Enable
    0x74: ip (R, 8-bit) - Interrupt Pending
    """

    # ==================== FU740 Register ====================
    sckdiv  = pl.Register(12, f'sckdiv_{name}', reset_value=0x003)
    sckmode = pl.Register(2, f'sckmode_{name}', reset_value=0)
    csid    = pl.Register(32, f'csid_{name}', reset_value=0)
    csdef   = pl.Register(1, f'csdef_{name}', reset_value=0x1)
    csmode  = pl.Register(2, f'csmode_{name}', reset_value=0)
    delay0  = pl.Register(32, f'delay0_{name}', reset_value=0x00010001)
    delay1  = pl.Register(32, f'delay1_{name}', reset_value=0x00000001)
    fmt     = pl.Register(32, f'fmt_{name}', reset_value=0x00080000)
    txmark  = pl.Register(3, f'txmark_{name}', reset_value=0)
    rxmark  = pl.Register(3, f'rxmark_{name}', reset_value=0)
    fctrl   = pl.Register(1, f'fctrl_{name}', reset_value=0x1)
    ffmt    = pl.Register(32, f'ffmt_{name}', reset_value=0x00030007)
    ie      = pl.Register(2, f'ie_{name}', reset_value=0)
    ip      = pl.Register(8, f'ip_{name}', reset_value=0)
    
    # ==================== CS Control basierend auf csdef ====================
    # csdef steuert CS direkt: 0=active (low), 1=inactive (high)
    # Wir nutzen csdef als manuelles CS-Register (1:1 Ersatz für cs_reg)
    cs_active = pl.WireVector(1, f'cs_active_{name}')
    cs_active <<= csdef

    # ==================== Wishbone-Antwort-Signale ====================
    wb_data_o = pl.WireVector(32, f'wb_data_o_{name}')
    wb_ack = pl.WireVector(1, f'wb_ack_{name}')

    # ==================== FIFO-Enable-Wires ====================
    tx_wr_en_w = pl.WireVector(1, f'tx_wr_en_{name}')
    rx_rd_en_w = pl.WireVector(1, f'rx_rd_en_{name}')

    # ==================== FIFOs ====================
    tx_rd_en_wire = pl.WireVector(1, name=f'tx_rd_en_{name}')
    tx_dout, txf = fifo(depth_tx, 8,
                        wr_en = tx_wr_en_w,
                        data_in = wb_data_i[0:8],
                        rd_en = tx_rd_en_wire,
                        watermark = txmark,  # FU740: TX warnt wenn <= txmark
                        name = f'tx_{name}')

    rx_wr_en_w = pl.WireVector(1, name=f'rx_wr_en_{name}')
    rx_data_in_w = pl.WireVector(8, name=f'rx_data_in_{name}')
    rx_dout, rxf = fifo(depth_rx, 8,
                        wr_en = rx_wr_en_w,
                        data_in = rx_data_in_w,
                        rd_en = rx_rd_en_w,
                        watermark = rxmark,  # FU740: RX warnt wenn >= rxmark
                        name = f'rx_{name}')

    # ==================== FIFO-Enable kombinatorisch zuweisen ====================
    tx_wr_en_w <<= wb_stb & wb_we & (wb_addr == 0x48) & ~txf['full']
    rx_rd_en_w <<= wb_stb & ~wb_we & (wb_addr == 0x4C) & ~rxf['empty']
    
    # ==================== Interrupt Pending Logic ====================
    # ip[0] = txwm_ip: TX FIFO at or below watermark (needs refill)
    # ip[1] = rxwm_ip: RX FIFO at or above watermark (needs reading)
    # Interrupts sind nur aktiv wenn sie auch im IE-Register enabled sind
    
    txwm_ip = txf['below_wm'] & ie[0]  # TX watermark interrupt pending
    rxwm_ip = rxf['above_wm'] & ie[1]  # RX watermark interrupt pending
    
    ip.next <<= pl.concat(
        pl.Const(0, 6),  # Bits [7:2] reserved/unused
        rxwm_ip,         # Bit [1]: RX watermark interrupt
        txwm_ip          # Bit [0]: TX watermark interrupt
    )

    # ==================== Wishbone Memory Map ====================
    with pl.conditional_assignment:
        # === WRITE ===
        with wb_stb & wb_we:
            wb_ack |= 1
            # FU740 Register
            with wb_addr == 0x00: sckdiv.next |= wb_data_i[0:12]
            with wb_addr == 0x04: sckmode.next |= wb_data_i[0:2]
            with wb_addr == 0x10: csid.next |= wb_data_i
            with wb_addr == 0x14: csdef.next |= wb_data_i[0]
            with wb_addr == 0x18: csmode.next |= wb_data_i[0:2]
            with wb_addr == 0x28: delay0.next |= wb_data_i
            with wb_addr == 0x2C: delay1.next |= wb_data_i
            with wb_addr == 0x40: fmt.next |= wb_data_i
            with wb_addr == 0x50: txmark.next |= wb_data_i[0:3]
            with wb_addr == 0x54: rxmark.next |= wb_data_i[0:3]
            with wb_addr == 0x60: fctrl.next |= wb_data_i[0]
            with wb_addr == 0x64: ffmt.next |= wb_data_i
            with wb_addr == 0x70: ie.next |= wb_data_i[0:2]
            # 0x48 (txdata): Push passiert über tx_wr_en_w

        # === READ ===
        with wb_stb & ~wb_we:
            wb_ack |= 1
            # FU740 Register
            with wb_addr == 0x00: wb_data_o |= sckdiv
            with wb_addr == 0x04: wb_data_o |= sckmode
            with wb_addr == 0x10: wb_data_o |= csid
            with wb_addr == 0x14: wb_data_o |= csdef
            with wb_addr == 0x18: wb_data_o |= csmode
            with wb_addr == 0x28: wb_data_o |= delay0
            with wb_addr == 0x2C: wb_data_o |= delay1
            with wb_addr == 0x40: wb_data_o |= fmt
            with wb_addr == 0x48:
                wb_data_o |= pl.concat(txf['full'], pl.Const(0, 31))
            with wb_addr == 0x4C:
                wb_data_o |= pl.concat(rxf['empty'], pl.Const(0, 23), rx_dout)
            with wb_addr == 0x50: wb_data_o |= txmark
            with wb_addr == 0x54: wb_data_o |= rxmark
            with wb_addr == 0x60: wb_data_o |= fctrl
            with wb_addr == 0x64: wb_data_o |= ffmt
            with wb_addr == 0x70: wb_data_o |= ie
            with wb_addr == 0x74: wb_data_o |= ip

    # ==================== SPI Clock ====================
    # Nutzt sckdiv und sckmode (FU740-kompatibel)
    div_cnt = pl.Register(16, name=f'divcnt_{name}')
    sclk_int = pl.Register(1, name=f'sclk_int_{name}')
    cs_o = pl.Register(1, name=f'cs_o_{name}')
    SCLK = pl.WireVector(1, name=f'SCLK_{name}')
    io_out = pl.Register(4, name=f'io_out_{name}')

    sclk_en = (cs_active == 0)
    safe_div = pl.select(sckdiv == 0, 1, sckdiv)

    with pl.conditional_assignment:
        with sclk_en:
            with div_cnt == 0:
                div_cnt.next |= safe_div
                sclk_int.next |= ~sclk_int
            with div_cnt != 0:
                div_cnt.next |= div_cnt - 1
        with ~sclk_en:
            div_cnt.next |= safe_div
            sclk_int.next |= sckmode[1]  # CPOL

    SCLK <<= sclk_int

    rising, falling, sample_edge, shift_edge = _edges(SCLK, sckmode[1], sckmode[0], name)

    # ==================== Format Helper Wires (aus FU740 fmt) ====================
    qspi_mode = pl.WireVector(1, f'qspi_mode_{name}')
    qspi_mode <<= (fmt[0:2] == 2)  # proto==2 → Quad-SPI (Bits 0-1)
    
    lsb_first = pl.WireVector(1, f'lsb_first_{name}')
    lsb_first <<= fmt[2]  # endian bit (Bit 2)

    # ==================== Shifter & State ====================
    tx_shreg = pl.Register(8, name=f'tx_sh_{name}')
    rx_shreg = pl.Register(8, name=f'rx_sh_{name}')
    bit_cnt = pl.Register(3, name=f'bitcnt_{name}')
    rx_bitcnt = pl.Register(4, name=f'rx_bitcnt_{name}')
    busy = pl.Register(1, name=f'busy_{name}')

    miso_q = pl.Register(1, name=f'miso_q_{name}')
    mosi_q = pl.Register(1, name=f'mosi_q_{name}')
    io_in_q = pl.Register(4, name=f'io_in_q_{name}')

    # Frame-Start
    prev_cs = pl.Register(1, name=f'prev_cs_{name}')
    prev_cs.next <<= cs_active
    prev_cs_rx = pl.Register(1, name=f'prev_cs_rx_{name}')
    prev_cs_rx.next <<= cs_active
    frame_end = (prev_cs_rx == 0) & (cs_active == 1)
    
    tx_has_data_now = ~txf['empty']
    start_frame = (prev_cs == 1) & (cs_active == 0) & tx_has_data_now

    tx_src_now = tx_dout

    # ==================== TX-Engine ====================
    with pl.conditional_assignment:
        # CS high = Reset
        with (cs_active == 1):
            busy.next |= 0
            bit_cnt.next |= 0
            mosi_q.next |= 0
            cs_o.next |= 1
            tx_shreg.next |= 0
            io_out.next |= 0

        # Frame Start
        with start_frame:
            busy.next |= 1
            cs_o.next |= 0
            bit_cnt.next |= pl.select(qspi_mode, truecase=4, falsecase=7)
            tx_shreg.next |= tx_src_now
            mosi_q.next |= tx_src_now[7]
            io_out.next |= pl.select(
                qspi_mode,
                truecase=tx_src_now[4:8],
                falsecase=pl.concat(pl.Const(0, 3), tx_src_now[7])
            )

        # Shift edge
        with (cs_active == 0) & shift_edge & ~start_frame:
            cs_o.next |= 0
            
            with bit_cnt == 0:
                bit_cnt.next |= pl.select(qspi_mode, truecase=4, falsecase=7)
                tx_shreg.next |= tx_src_now
                mosi_q.next |= tx_src_now[7]
                io_out.next |= pl.select(
                    qspi_mode,
                    truecase=tx_src_now[4:8],
                    falsecase=pl.concat(pl.Const(0, 3), tx_src_now[7])
                )
            
            with bit_cnt != 0:
                bit_cnt.next |= bit_cnt - pl.select(qspi_mode, truecase=4, falsecase=1)
                tx_shreg_shifted = pl.select(
                    qspi_mode,
                    truecase=pl.concat(pl.Const(0, 4), tx_shreg[4:8]),
                    falsecase=pl.concat(tx_shreg[0:7], pl.Const(0))
                )
                tx_shreg.next |= tx_shreg_shifted
                mosi_q.next |= tx_shreg[6]
                io_out.next |= pl.select(
                    qspi_mode,
                    truecase=tx_shreg[0:4],
                    falsecase=pl.concat(pl.Const(0, 3), tx_shreg[6])
                )
        
        # CS low, kein shift_edge
        with (cs_active == 0) & ~shift_edge & ~start_frame:
            busy.next |= busy
            bit_cnt.next |= bit_cnt
            mosi_q.next |= mosi_q
            cs_o.next |= cs_o
            tx_shreg.next |= tx_shreg
            io_out.next |= io_out

        # Sonst
        with pl.otherwise:
            busy.next |= busy
            bit_cnt.next |= bit_cnt
            mosi_q.next |= mosi_q
            cs_o.next |= cs_o
            tx_shreg.next |= tx_shreg
            io_out.next |= io_out

    # Prefetch
    tx_rd_en_wire <<= ((start_frame & ~txf['empty']) |
                      ((cs_active == 0) & shift_edge & (bit_cnt == 0) & ~txf['empty']))

    # ==================== RX-Engine ====================
    # Input-Capture auf der Shift-Flanke
    with pl.conditional_assignment:
        with cs_active == 1:
            miso_q.next |= 0
            io_in_q.next |= 0
        with (cs_active == 0) & shift_edge:
            miso_q.next |= io_in[0]
            io_in_q.next |= io_in[0:4]
        with pl.otherwise:
            miso_q.next |= miso_q
            io_in_q.next |= io_in_q

    # Nächstes RX-Byte
    next_rx = pl.WireVector(8, name=f'next_rx_{name}')

    with pl.conditional_assignment:
        with qspi_mode:  # QSPI
            with lsb_first:  # lsb_first
                next_rx |= pl.concat(rx_shreg[0:4], io_in_q)
            with ~lsb_first:
                next_rx |= pl.concat(rx_shreg[0:4], io_in_q)
        
        with ~qspi_mode:  # SPI
            with lsb_first:  # lsb_first
                next_rx |= pl.concat(miso_q, rx_shreg[0:7])
            with ~lsb_first:
                next_rx |= pl.concat(rx_shreg[0:7], miso_q)

    # RX-Write-Enable
    byte_full = pl.select(qspi_mode, truecase=(rx_bitcnt == 4), falsecase=(rx_bitcnt == 7))

    rx_data_in_w <<= next_rx
    rx_wr_en_w <<= ((cs_active == 0) & sample_edge & byte_full) | \
                   (frame_end & (rx_bitcnt != 0))

    # RX State Machine
    with pl.conditional_assignment:
        with cs_active == 1:
            rx_shreg.next |= 0
            rx_bitcnt.next |= 0

        with (cs_active == 0) & sample_edge:
            rx_shreg.next |= next_rx
            
            with byte_full:
                rx_bitcnt.next |= 0
            with ~byte_full:
                increment = pl.select(qspi_mode, truecase=4, falsecase=1)
                rx_bitcnt.next |= rx_bitcnt + increment

        with pl.otherwise:
            rx_shreg.next |= rx_shreg
            rx_bitcnt.next |= rx_bitcnt


    # ==================== Debug-Signale ====================
    dbg_rxbits = pl.Output(4, f'dbg_rxbits_{name}')
    dbg_rxbits <<= rx_bitcnt
    dbg_rxwe = pl.Output(1, f'dbg_rxwe_{name}')
    dbg_rxwe <<= rx_wr_en_w
    dbg_samp = pl.Output(1, f'dbg_samp_{name}')
    dbg_samp <<= sample_edge & (cs_active == 0)

    # ==================== Interrupt Output ====================
    # IRQ ist kombinatorisch - reagiert SOFORT auf Watermark-Änderungen
    # Kein Register, damit es im gleichen Zyklus aktualisiert wird!
    irq_o = pl.WireVector(1, f'irq_o_{name}')
    irq_o <<= (txwm_ip | rxwm_ip)

    # ==================== Rückgabe ====================
    return io_out, SCLK, cs_o, wb_data_o, wb_ack, irq_o